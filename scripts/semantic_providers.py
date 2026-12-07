from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import symtable
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gate_common  # noqa: E402

VALID_POLICIES = frozenset({"block", "partial", "skip"})

_GO_TYPES_INSPECTOR_SRC = r'''package main

import (
	"encoding/json"
	"go/ast"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type traceStep struct {
	Role   string `json:"role"`
	File   string `json:"file"`
	Line   int    `json:"line"`
	Symbol string `json:"symbol"`
	Detail string `json:"detail"`
}

type finding struct {
	RuleID   string      `json:"rule_id"`
	Severity string      `json:"severity"`
	File     string      `json:"file"`
	Line     int         `json:"line"`
	Detail   string      `json:"detail"`
	TypeInfo string      `json:"type_info"`
	Trace    []traceStep `json:"trace,omitempty"`
}

func collectGoConstVars(f *ast.File) map[string]bool {
	consts := make(map[string]bool)
	tainted := make(map[string]bool)
	for _, decl := range f.Decls {
		gd, ok := decl.(*ast.GenDecl)
		if !ok || gd.Tok != token.CONST {
			continue
		}
		for _, spec := range gd.Specs {
			if vs, ok2 := spec.(*ast.ValueSpec); ok2 {
				for _, nm := range vs.Names {
					consts[nm.Name] = true
				}
			}
		}
	}
	ast.Inspect(f, func(n ast.Node) bool {
		asg, ok := n.(*ast.AssignStmt)
		if !ok {
			return true
		}
		for i, rhs := range asg.Rhs {
			if i >= len(asg.Lhs) {
				continue
			}
			id, ok2 := asg.Lhs[i].(*ast.Ident)
			if !ok2 {
				continue
			}
			if isConstOrLitGoExpr(rhs, consts) && !tainted[id.Name] && asg.Tok == token.DEFINE {
				consts[id.Name] = true
			} else {
				delete(consts, id.Name)
				tainted[id.Name] = true
			}
		}
		return true
	})
	return consts
}

func isConstOrLitGoExpr(expr ast.Expr, constVars map[string]bool) bool {
	switch e := expr.(type) {
	case *ast.BasicLit:
		return true
	case *ast.Ident:
		return constVars[e.Name]
	case *ast.ParenExpr:
		return isConstOrLitGoExpr(e.X, constVars)
	case *ast.BinaryExpr:
		if e.Op == token.ADD {
			return isConstOrLitGoExpr(e.X, constVars) && isConstOrLitGoExpr(e.Y, constVars)
		}
		return false
	default:
		return false
	}
}

func exprUsesTainted(expr ast.Expr, tainted map[string][]traceStep) (string, bool) {
	found := ""
	ast.Inspect(expr, func(n ast.Node) bool {
		if found != "" {
			return false
		}
		if id, ok := n.(*ast.Ident); ok {
			if _, ok2 := tainted[id.Name]; ok2 {
				found = id.Name
				return false
			}
		}
		return true
	})
	return found, found != ""
}

func exprIsGoTaintSource(expr ast.Expr) bool {
	found := false
	ast.Inspect(expr, func(n ast.Node) bool {
		if found {
			return false
		}
		if call, ok := n.(*ast.CallExpr); ok {
			if sel, ok2 := call.Fun.(*ast.SelectorExpr); ok2 {
				name := sel.Sel.Name
				if name == "FormValue" || name == "PostFormValue" ||
					name == "Query" || name == "Param" || name == "Get" ||
					name == "Header" || name == "Cookie" {
					found = true
					return false
				}
			}
		}
		return true
	})
	return found
}

func goFuncParams(fn *ast.FuncDecl) []string {
	var out []string
	if fn.Type.Params == nil {
		return out
	}
	for _, field := range fn.Type.Params.List {
		for _, nm := range field.Names {
			out = append(out, nm.Name)
		}
	}
	return out
}

func goFuncIsHandler(fn *ast.FuncDecl, info *types.Info) bool {
	if fn.Type.Params == nil {
		return false
	}
	for _, field := range fn.Type.Params.List {
		if tv, ok := info.Types[field.Type]; ok && tv.Type != nil {
			ts := tv.Type.String()
			if strings.Contains(ts, "http.Request") || strings.Contains(ts, "gin.Context") {
				return true
			}
		}
		if star, ok := field.Type.(*ast.StarExpr); ok {
			if sel, ok2 := star.X.(*ast.SelectorExpr); ok2 {
				if sel.Sel.Name == "Request" || sel.Sel.Name == "Context" {
					return true
				}
			}
		}
	}
	return false
}

func main() {
	if len(os.Args) < 2 {
		os.Exit(2)
	}
	root := os.Args[1]
	fset := token.NewFileSet()
	var files []*ast.File
	var paths []string
	_ = filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			n := d.Name()
			if n == ".git" || n == "vendor" || n == "node_modules" || n == ".venv" {
				return filepath.SkipDir
			}
			return nil
		}
		if strings.HasSuffix(p, ".go") && !strings.HasSuffix(p, "_test.go") {
			f, perr := parser.ParseFile(fset, p, nil, 0)
			if perr == nil {
				files = append(files, f)
				paths = append(paths, p)
			}
		}
		return nil
	})
	if len(files) == 0 {
		_ = json.NewEncoder(os.Stdout).Encode([]finding{})
		return
	}
	info := &types.Info{
		Types: make(map[ast.Expr]types.TypeAndValue),
		Defs:  make(map[*ast.Ident]types.Object),
		Uses:  make(map[*ast.Ident]types.Object),
	}
	cfg := types.Config{
		Importer: importer.Default(),
		Error:    func(error) {},
	}
	_, _ = cfg.Check("target", fset, files, info)
	var out []finding
	for _, f := range files {
		constVars := collectGoConstVars(f)
		ast.Inspect(f, func(n ast.Node) bool {
			if cl, ok := n.(*ast.CompositeLit); ok {
				if tv, exists := info.Types[cl]; exists && tv.Type != nil {
					tname := strings.TrimPrefix(tv.Type.String(), "*")
					if tname == "net/http.Client" {
						hasTimeout := false
						for _, elt := range cl.Elts {
							if kv, ok2 := elt.(*ast.KeyValueExpr); ok2 {
								if id, ok3 := kv.Key.(*ast.Ident); ok3 && id.Name == "Timeout" {
									hasTimeout = true
								}
							}
						}
						if !hasTimeout {
							pos := fset.Position(cl.Pos())
							rel, rerr := filepath.Rel(root, pos.Filename)
							if rerr != nil {
								rel = pos.Filename
							}
							out = append(out, finding{
								RuleID:   "BE_GO_HTTP_CLIENT_NO_TIMEOUT",
								Severity: "error",
								File:     filepath.ToSlash(rel),
								Line:     pos.Line,
								Detail:   "net/http.Client literal without Timeout (go/types)",
								TypeInfo: tv.Type.String(),
							})
						}
					}
				}
			}
			if call, ok := n.(*ast.CallExpr); ok {
				if sel, ok2 := call.Fun.(*ast.SelectorExpr); ok2 {
					mname := sel.Sel.Name
					isSQL := mname == "Query" || mname == "QueryContext" ||
						mname == "Exec" || mname == "ExecContext"
					if isSQL {
						if tv, exists := info.Types[sel.X]; exists && tv.Type != nil {
							tname := strings.TrimPrefix(tv.Type.String(), "*")
							if tname == "database/sql.DB" || tname == "database/sql.Tx" {
								qIdx := 0
								if strings.HasSuffix(mname, "Context") {
									qIdx = 1
								}
								if len(call.Args) > qIdx {
									if !isConstOrLitGoExpr(call.Args[qIdx], constVars) {
										pos := fset.Position(call.Pos())
										rel, rerr := filepath.Rel(root, pos.Filename)
										if rerr != nil {
											rel = pos.Filename
										}
										msg := "non-literal SQL passed to " + tname + "." + mname +
											" (go/types)"
										out = append(out, finding{
											RuleID:   "SEC_APP_INJECTION_SQL_OR_CMD",
											Severity: "error",
											File:     filepath.ToSlash(rel),
											Line:     pos.Line,
											Detail:   msg,
											TypeInfo: tv.Type.String(),
										})
									}
								}
							}
						}
					}
				}
			}
			return true
		})
	}
	if out == nil {
		out = []finding{}
	}
	type fnEntry struct {
		rel string
		fn  *ast.FuncDecl
	}
	fnMap := make(map[string][]fnEntry)
	for _, f := range files {
		posF := fset.Position(f.Pos())
		relF, rerr := filepath.Rel(root, posF.Filename)
		if rerr != nil {
			relF = posF.Filename
		}
		relF = filepath.ToSlash(relF)
		for _, decl := range f.Decls {
			if fd, ok := decl.(*ast.FuncDecl); ok && fd.Body != nil {
				fnMap[fd.Name.Name] = append(fnMap[fd.Name.Name], fnEntry{rel: relF, fn: fd})
			}
		}
	}
	type fnKey struct {
		rel  string
		name string
		line int
	}
	taintedParams := make(map[fnKey]map[string][]traceStep)
	for name, entries := range fnMap {
		for _, ent := range entries {
			localTaint := make(map[string][]traceStep)
			if goFuncIsHandler(ent.fn, info) {
				for _, p := range goFuncParams(ent.fn) {
					if p != "w" && p != "r" && p != "c" && p != "ctx" && p != "db" {
						localTaint[p] = []traceStep{{
							Role:   "source",
							File:   ent.rel,
							Line:   fset.Position(ent.fn.Pos()).Line,
							Symbol: p,
							Detail: "HTTP handler parameter '" + p + "'",
						}}
					}
				}
			}
			ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
				if asg, ok := n.(*ast.AssignStmt); ok {
					for i, rhs := range asg.Rhs {
						if i >= len(asg.Lhs) {
							continue
						}
						if id, ok2 := asg.Lhs[i].(*ast.Ident); ok2 {
							_, taintedRHS := exprUsesTainted(rhs, localTaint)
							if taintedRHS || exprIsGoTaintSource(rhs) {
								if _, exists := localTaint[id.Name]; !exists {
									localTaint[id.Name] = []traceStep{{
										Role:   "source",
										File:   ent.rel,
										Line:   fset.Position(asg.Pos()).Line,
										Symbol: id.Name,
										Detail: "tainted assignment in " + name,
									}}
								}
							}
						}
					}
				}
				return true
			})
			ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
				call, ok := n.(*ast.CallExpr)
				if !ok {
					return true
				}
				cname := ""
				if id, ok2 := call.Fun.(*ast.Ident); ok2 {
					cname = id.Name
				} else if sel, ok2 := call.Fun.(*ast.SelectorExpr); ok2 {
					cname = sel.Sel.Name
				}
				callees, ok3 := fnMap[cname]
				if !ok3 {
					return true
				}
				for idx, arg := range call.Args {
					if sym, ok4 := exprUsesTainted(arg, localTaint); ok4 {
						for _, ce := range callees {
							cparams := goFuncParams(ce.fn)
							if idx < len(cparams) {
								ceLn := fset.Position(ce.fn.Pos()).Line
								pk := fnKey{rel: ce.rel, name: ce.fn.Name.Name, line: ceLn}
								if taintedParams[pk] == nil {
									taintedParams[pk] = make(map[string][]traceStep)
								}
								if _, exists := taintedParams[pk][cparams[idx]]; !exists {
									msg := "tainted arg passed to " + cname +
										"(" + cparams[idx] + ")"
									taintedParams[pk][cparams[idx]] = append(
										append([]traceStep{}, localTaint[sym]...),
										traceStep{
											Role:   "propagator",
											File:   ent.rel,
											Line:   fset.Position(call.Pos()).Line,
											Symbol: cname,
											Detail: msg,
										},
									)
								}
							}
						}
					}
				}
				return true
			})
		}
	}
	for hop := 0; hop < 4; hop++ {
		changed := false
		for _, entries := range fnMap {
			for _, ent := range entries {
				entLn := fset.Position(ent.fn.Pos()).Line
				pk := fnKey{rel: ent.rel, name: ent.fn.Name.Name, line: entLn}
				seedSrc := taintedParams[pk]
				if len(seedSrc) == 0 {
					continue
				}
				seed := make(map[string][]traceStep)
				for k, v := range seedSrc {
					seed[k] = v
				}
				ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
					if asg, ok := n.(*ast.AssignStmt); ok {
						for i, rhs := range asg.Rhs {
							if i >= len(asg.Lhs) {
								continue
							}
							if id, ok2 := asg.Lhs[i].(*ast.Ident); ok2 {
								if sym, ok3 := exprUsesTainted(rhs, seed); ok3 {
									if _, exists := seed[id.Name]; !exists {
										seed[id.Name] = append(
											append([]traceStep{}, seed[sym]...),
											traceStep{
												Role:   "propagator",
												File:   ent.rel,
												Line:   fset.Position(asg.Pos()).Line,
												Symbol: id.Name,
												Detail: "tainted param in " + ent.fn.Name.Name,
											},
										)
									}
								}
							}
						}
					}
					return true
				})
				ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
					call, ok := n.(*ast.CallExpr)
					if !ok {
						return true
					}
					cname := ""
					if id, ok2 := call.Fun.(*ast.Ident); ok2 {
						cname = id.Name
					} else if sel, ok2 := call.Fun.(*ast.SelectorExpr); ok2 {
						cname = sel.Sel.Name
					}
					callees, ok3 := fnMap[cname]
					if !ok3 {
						return true
					}
					for idx, arg := range call.Args {
						if sym, ok4 := exprUsesTainted(arg, seed); ok4 {
							for _, ce := range callees {
								cparams := goFuncParams(ce.fn)
								if idx < len(cparams) {
									ceLn := fset.Position(ce.fn.Pos()).Line
									ck := fnKey{rel: ce.rel, name: ce.fn.Name.Name, line: ceLn}
									if taintedParams[ck] == nil {
										taintedParams[ck] = make(map[string][]traceStep)
									}
									if _, exists := taintedParams[ck][cparams[idx]]; !exists {
										fMsg := "forwarded to " + cname + "(" + cparams[idx] + ")"
										taintedParams[ck][cparams[idx]] = append(
											append([]traceStep{}, seed[sym]...),
											traceStep{
												Role:   "propagator",
												File:   ent.rel,
												Line:   fset.Position(call.Pos()).Line,
												Symbol: cname,
												Detail: fMsg,
											},
										)
										changed = true
									}
								}
							}
						}
					}
					return true
				})
			}
		}
		if !changed {
			break
		}
	}
	idxByLoc := make(map[string]int)
	for i, f := range out {
		idxByLoc[f.File+":"+strconv.Itoa(f.Line)] = i
	}
	for _, entries := range fnMap {
		for _, ent := range entries {
			entLn := fset.Position(ent.fn.Pos()).Line
			pk := fnKey{rel: ent.rel, name: ent.fn.Name.Name, line: entLn}
			seedSrc := taintedParams[pk]
			if len(seedSrc) == 0 {
				continue
			}
			seed := make(map[string][]traceStep)
			for k, v := range seedSrc {
				seed[k] = v
			}
			ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
				if asg, ok := n.(*ast.AssignStmt); ok {
					for i, rhs := range asg.Rhs {
						if i >= len(asg.Lhs) {
							continue
						}
						if id, ok2 := asg.Lhs[i].(*ast.Ident); ok2 {
							if sym, ok3 := exprUsesTainted(rhs, seed); ok3 {
								if _, exists := seed[id.Name]; !exists {
									seed[id.Name] = seed[sym]
								}
							}
						}
					}
				}
				return true
			})
			ast.Inspect(ent.fn.Body, func(n ast.Node) bool {
				call, ok := n.(*ast.CallExpr)
				if !ok {
					return true
				}
				sel, ok2 := call.Fun.(*ast.SelectorExpr)
				if !ok2 {
					return true
				}
				mname := sel.Sel.Name
				isSQL := mname == "Query" || mname == "QueryContext" ||
					mname == "Exec" || mname == "ExecContext"
				isCmd := mname == "Command" || mname == "CommandContext"
				if !isSQL && !isCmd {
					return true
				}
				argIdx := 0
				if strings.HasSuffix(mname, "Context") {
					argIdx = 1
				}
				if len(call.Args) <= argIdx {
					return true
				}
				if sym, ok3 := exprUsesTainted(call.Args[argIdx], seed); ok3 {
					ln := fset.Position(call.Pos()).Line
					sk := ent.rel + ":" + string(rune(ln))
					tr := append(append([]traceStep{}, seed[sym]...), traceStep{
						Role:   "sink",
						File:   ent.rel,
						Line:   ln,
						Symbol: mname,
						Detail: "tainted argument reaches " + mname + "()",
					})
					nf := finding{
						RuleID:   "SEC_APP_INJECTION_SQL_OR_CMD",
						Severity: "error",
						File:     ent.rel,
						Line:     ln,
						Detail:   "Inter-procedural Go taint reaches " + mname + "() (go/types)",
						TypeInfo: "interprocedural",
						Trace:    tr,
					}
					if prevIdx, exists := idxByLoc[sk]; exists {
						out[prevIdx] = nf
					} else {
						idxByLoc[sk] = len(out)
						out = append(out, nf)
					}
				}
				return true
			})
		}
	}
	_ = json.NewEncoder(os.Stdout).Encode(out)
}
'''


def resolve_provider_policy(
    provider: str,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> str:
    raw_map = repo_cfg.get("semantic_providers")
    if isinstance(raw_map, dict):
        raw_val = str(raw_map.get(provider, "")).strip().lower()
        if raw_val in VALID_POLICIES:
            return raw_val
    if strict_semantic:
        return "block"
    return "skip"


def _ensure_go_types_binary(go_bin: str, *, build_timeout_sec: int = 45) -> Path | None:
    src_hash = hashlib.sha256(_GO_TYPES_INSPECTOR_SRC.encode("utf-8")).hexdigest()[:12]
    ext = ".exe" if os.name == "nt" else ""
    bin_path = Path(tempfile.gettempdir()) / f"dev_skills_gotypes_{src_hash}{ext}"
    if bin_path.is_file():
        return bin_path
    with tempfile.TemporaryDirectory(prefix="dev_skills_gotypes_build_") as tmp:
        helper_fp = Path(tmp) / "inspect.go"
        helper_fp.write_text(_GO_TYPES_INSPECTOR_SRC, encoding="utf-8")
        try:
            proc = subprocess.run(
                [go_bin, "build", "-o", str(bin_path), str(helper_fp)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=build_timeout_sec,
                check=False,
            )
            if proc.returncode == 0 and bin_path.is_file():
                return bin_path
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def run_go_types_provider(root: Path, *, timeout_sec: int = 30) -> dict[str, Any]:
    go_bin = shutil.which("go")
    if not go_bin:
        return {
            "provider": "go_types",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "go binary not found on PATH",
        }
    go_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "vendor", "node_modules", ".venv"})
        if p.suffix.lower() == ".go" and not p.name.endswith("_test.go")
    ]
    if not go_files:
        return {
            "provider": "go_types",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no non-test .go files found",
        }
    cached_bin = _ensure_go_types_binary(go_bin)
    with tempfile.TemporaryDirectory(prefix="dev_skills_gotypes_") as tmp:
        if cached_bin is not None:
            cmd = [str(cached_bin), str(root)]
        else:
            helper_fp = Path(tmp) / "inspect.go"
            helper_fp.write_text(_GO_TYPES_INSPECTOR_SRC, encoding="utf-8")
            cmd = [go_bin, "run", str(helper_fp), str(root)]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": str(exc),
            }
        if proc.returncode != 0:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": (proc.stderr or proc.stdout or f"exit={proc.returncode}")[:240],
            }
        try:
            raw_items = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError as exc:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": f"bad json: {exc}",
            }
        findings: list[dict[str, Any]] = []
        for item in raw_items if isinstance(raw_items, list) else []:
            if not isinstance(item, dict):
                continue
            rel = str(item.get("file") or "")
            ln = int(item.get("line") or 0)
            rid = str(item.get("rule_id") or "BE_GO_HTTP_CLIENT_NO_TIMEOUT")
            tinfo = str(item.get("type_info") or "")
            detail = str(item.get("detail") or "")
            raw_trace = item.get("trace")
            trace_list = (
                [dict(st) for st in raw_trace if isinstance(st, dict)]
                if isinstance(raw_trace, list) and raw_trace
                else [
                    {
                        "role": "type_check",
                        "file": rel,
                        "line": ln,
                        "symbol": tinfo,
                        "detail": detail,
                    }
                ]
            )
            findings.append(
                {
                    "gate": "semantic:go_types",
                    "rule_id": rid,
                    "severity": str(item.get("severity") or "error"),
                    "file": rel,
                    "line": ln,
                    "message": detail,
                    "detail": detail,
                    "trace": trace_list,
                }
            )
        return {
            "provider": "go_types",
            "status": "PASS" if not findings else "FAIL",
            "findings": findings,
            "scanned_files": len(go_files),
        }


def run_semantic_providers(
    root: Path,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> dict[str, Any]:
    return run_all_semantic_providers(root, repo_cfg, strict_semantic=strict_semantic)


_TSC_LINE_RE = re.compile(r"^(.+?)\((\d+),(\d+)\):\s+error\s+(TS\d+):\s+(.+)$")


def run_ts_compiler_provider(root: Path, *, timeout_sec: int = 20) -> dict[str, Any]:
    ts_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "node_modules", "dist", "build"})
        if p.suffix.lower() in {".ts", ".tsx"} and not p.name.endswith(".d.ts")
    ]
    if not ts_files:
        return {
            "provider": "ts_compiler",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .ts/.tsx files found",
        }
    local_tsc = root / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    tsc_bin = str(local_tsc) if local_tsc.is_file() else shutil.which("tsc")
    if not tsc_bin:
        return {
            "provider": "ts_compiler",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "tsc binary not found on PATH or node_modules/.bin",
        }
    cmd = [tsc_bin, "--noEmit", "--pretty", "false"]
    if not (root / "tsconfig.json").is_file():
        cmd.extend(str(p) for p in ts_files[:50])
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"provider": "ts_compiler", "status": "ERROR", "findings": [], "detail": str(exc)}

    findings: list[dict[str, Any]] = []
    for raw_ln in (proc.stdout + "\n" + proc.stderr).splitlines():
        m = _TSC_LINE_RE.match(raw_ln.strip())
        if not m:
            continue
        fpath, ln_s, _, code, msg = m.groups()
        ln = int(ln_s)
        findings.append(
            {
                "gate": "semantic:ts_compiler",
                "rule_id": f"SEMANTIC_{code}",
                "severity": "error",
                "file": fpath.replace("\\", "/"),
                "line": ln,
                "message": msg,
                "detail": msg,
                "trace": [
                    {
                        "role": "type_check",
                        "file": fpath.replace("\\", "/"),
                        "line": ln,
                        "symbol": code,
                        "detail": msg,
                    }
                ],
            }
        )
    return {
        "provider": "ts_compiler",
        "status": "FAIL" if (proc.returncode != 0 and findings) else "PASS",
        "findings": findings,
        "scanned_files": len(ts_files),
    }


_TS_FN_DEF_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)[^{;\n]*\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)(?:\s*:\s*[^=\n]+)?\s*=>\s*\{"
)
_TS_ROUTE_RE = re.compile(
    r"(?:app|router)\.(?:get|post|put|patch|delete)\s*\([^,]+,\s*(?:async\s+)?\(([^)]*)\)\s*=>\s*\{"
)
_TS_TAINT_SRC_RE = re.compile(
    r"\b(?:req\.(?:query|params|body|headers)|request\.(?:query|params|body|headers)|searchParams\.get|URLSearchParams)\b"
)
_TS_ASSIGN_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([^;\n]+)")
_TS_CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(([^()\n]*)\)")
_TS_SINK_RE = re.compile(
    r"(?:\.(?:query|execute|raw)\s*\(([^()\n]+)\)|\b(?:exec|execSync|eval)\s*\(([^()\n]+)\))"
)


def _extract_braced_block(text: str, open_brace_idx: int) -> tuple[str, int]:
    depth = 0
    in_sq = False
    in_dq = False
    in_bt = False
    i = open_brace_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and (in_sq or in_dq or in_bt):
            i += 2
            continue
        if not (in_dq or in_bt) and ch == "'":
            in_sq = not in_sq
        elif not (in_sq or in_bt) and ch == '"':
            in_dq = not in_dq
        elif not (in_sq or in_dq) and ch == "`":
            in_bt = not in_bt
        elif not (in_sq or in_dq or in_bt):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[open_brace_idx : i + 1], i + 1
        i += 1
    return text[open_brace_idx:], n


def _ts_expr_uses_tainted(expr: str, tainted: set[str]) -> str | None:
    if _TS_TAINT_SRC_RE.search(expr):
        return "req"
    for var in tainted:
        if re.search(rf"\b{re.escape(var)}\b", expr):
            return var
    return None


def _scan_ts_interprocedural_taint(
    root: Path, ts_files: list[Path], *, max_hops: int = 4
) -> list[dict[str, Any]]:
    fn_defs: dict[str, list[tuple[str, str, list[str], str, int]]] = {}
    route_blocks: list[tuple[str, list[str], str, int]] = []
    for fp in ts_files:
        text, enc_err = gate_common.read_source_safely(fp)
        if text is None or enc_err:
            continue
        rel = fp.relative_to(root).as_posix()
        for m in _TS_FN_DEF_RE.finditer(text):
            fname = m.group(1) or m.group(3) or ""
            raw_params = m.group(2) if m.group(1) else (m.group(4) or "")
            params = [
                p.split(":")[0].split("=")[0].strip() for p in raw_params.split(",") if p.strip()
            ]
            body, _ = _extract_braced_block(text, m.end() - 1)
            ln = text[: m.start()].count("\n") + 1
            if fname:
                fn_defs.setdefault(fname, []).append((rel, fname, params, body, ln))
        for m in _TS_ROUTE_RE.finditer(text):
            params = [
                p.split(":")[0].split("=")[0].strip() for p in m.group(1).split(",") if p.strip()
            ]
            body, _ = _extract_braced_block(text, m.end() - 1)
            ln = text[: m.start()].count("\n") + 1
            route_blocks.append((rel, params, body, ln))

    tainted_params: dict[tuple[str, str, int], dict[str, list[dict[str, Any]]]] = {}

    def _seed_block(
        rel: str,
        block_name: str,
        base_line: int,
        body: str,
        init_taint: dict[str, list[dict[str, Any]]],
    ) -> None:
        local_taint = dict(init_taint)
        for am in _TS_ASSIGN_RE.finditer(body):
            lhs, rhs = am.group(1), am.group(2)
            ln = base_line + body[: am.start()].count("\n")
            if _ts_expr_uses_tainted(rhs, set(local_taint)) is not None and lhs not in local_taint:
                local_taint[lhs] = [
                    {
                        "role": "source",
                        "file": rel,
                        "line": ln,
                        "symbol": lhs,
                        "detail": f"tainted assignment in {block_name}",
                    }
                ]
        for cm in _TS_CALL_RE.finditer(body):
            cname, raw_args = cm.group(1), cm.group(2)
            if cname not in fn_defs:
                continue
            args = [a.strip() for a in raw_args.split(",") if a.strip()]
            ln = base_line + body[: cm.start()].count("\n")
            for idx, arg in enumerate(args):
                if _ts_expr_uses_tainted(arg, set(local_taint)) is not None:
                    for c_rel, c_name, c_params, _c_body, c_ln in fn_defs[cname]:
                        if idx < len(c_params):
                            p_name = c_params[idx]
                            ckey = (c_rel, c_name, c_ln)
                            bucket = tainted_params.setdefault(ckey, {})
                            if p_name not in bucket:
                                bucket[p_name] = [
                                    {
                                        "role": "source",
                                        "file": rel,
                                        "line": ln,
                                        "symbol": cname,
                                        "detail": f"tainted arg passed to {cname}({p_name})",
                                    }
                                ]

    for rel, params, body, ln in route_blocks:
        init: dict[str, list[dict[str, Any]]] = {}
        if params:
            init[params[0]] = [
                {
                    "role": "source",
                    "file": rel,
                    "line": ln,
                    "symbol": params[0],
                    "detail": f"route handler request '{params[0]}'",
                }
            ]
        _seed_block(rel, "route_handler", ln, body, init)
    for fname, defs in fn_defs.items():
        for rel, _fn, _params, body, ln in defs:
            _seed_block(rel, fname, ln, body, {})

    for _hop in range(max_hops):
        changed = False
        for _fname, defs in fn_defs.items():
            for rel, fn, _params, body, ln in defs:
                fkey = (rel, fn, ln)
                seed = dict(tainted_params.get(fkey) or {})
                if not seed:
                    continue
                for am in _TS_ASSIGN_RE.finditer(body):
                    lhs, rhs = am.group(1), am.group(2)
                    hit = _ts_expr_uses_tainted(rhs, set(seed))
                    if hit is not None and lhs not in seed:
                        aln = ln + body[: am.start()].count("\n")
                        base_tr = seed.get(hit) or next(iter(seed.values()))
                        seed[lhs] = base_tr + [
                            {
                                "role": "propagator",
                                "file": rel,
                                "line": aln,
                                "symbol": lhs,
                                "detail": f"assigned from tainted param in {fn}",
                            }
                        ]
                for cm in _TS_CALL_RE.finditer(body):
                    cname, raw_args = cm.group(1), cm.group(2)
                    if cname not in fn_defs:
                        continue
                    args = [a.strip() for a in raw_args.split(",") if a.strip()]
                    cln = ln + body[: cm.start()].count("\n")
                    for idx, arg in enumerate(args):
                        hit = _ts_expr_uses_tainted(arg, set(seed))
                        if hit is not None:
                            base_tr = seed.get(hit) or next(iter(seed.values()))
                            for c_rel, c_name, c_params, _c_body, c_ln in fn_defs[cname]:
                                if idx < len(c_params):
                                    p_name = c_params[idx]
                                    ckey = (c_rel, c_name, c_ln)
                                    bucket = tainted_params.setdefault(ckey, {})
                                    if p_name not in bucket:
                                        bucket[p_name] = base_tr + [
                                            {
                                                "role": "propagator",
                                                "file": rel,
                                                "line": cln,
                                                "symbol": cname,
                                                "detail": f"forwarded to {cname}({p_name})",
                                            }
                                        ]
                                        changed = True
        if not changed:
            break

    findings: list[dict[str, Any]] = []
    seen_sinks: set[tuple[str, int]] = set()
    for _fname, defs in fn_defs.items():
        for rel, fn, _params, body, ln in defs:
            fkey = (rel, fn, ln)
            seed = dict(tainted_params.get(fkey) or {})
            if not seed:
                continue
            for am in _TS_ASSIGN_RE.finditer(body):
                lhs, rhs = am.group(1), am.group(2)
                hit = _ts_expr_uses_tainted(rhs, set(seed))
                if hit is not None and lhs not in seed:
                    seed[lhs] = seed.get(hit) or next(iter(seed.values()))
            for sm in _TS_SINK_RE.finditer(body):
                arg_expr = sm.group(1) or sm.group(2) or ""
                hit = _ts_expr_uses_tainted(arg_expr, set(seed))
                if hit is not None:
                    sln = ln + body[: sm.start()].count("\n")
                    if (rel, sln) in seen_sinks:
                        continue
                    seen_sinks.add((rel, sln))
                    sink_sym = sm.group(0).split("(", 1)[0].strip().lstrip(".")
                    trace = list(seed.get(hit) or next(iter(seed.values()))) + [
                        {
                            "role": "sink",
                            "file": rel,
                            "line": sln,
                            "symbol": sink_sym,
                            "detail": f"tainted argument reaches {sink_sym}()",
                        }
                    ]
                    findings.append(
                        {
                            "gate": "semantic:ts_semantic",
                            "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                            "severity": "error",
                            "file": rel,
                            "line": sln,
                            "message": (
                                f"Inter-procedural TS/JS taint ({len(trace) - 1} hops) "
                                f"reaches {sink_sym}() in {fn}()"
                            ),
                            "detail": f"Inter-procedural TS/JS taint reaches {sink_sym}()",
                            "trace": trace,
                        }
                    )
    return findings


def run_ts_semantic_provider(
    root: Path, *, timeout_sec: int = 20, require_tsc: bool = False
) -> dict[str, Any]:
    js_ts_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "node_modules", "dist", "build"})
        if p.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs"}
        and not p.name.endswith(".d.ts")
    ]
    if not js_ts_files:
        return {
            "provider": "ts_semantic",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .ts/.tsx/.js/.jsx files found",
        }
    findings = _scan_ts_interprocedural_taint(root, js_ts_files)
    if require_tsc:
        tsc_rep = run_ts_compiler_provider(root, timeout_sec=timeout_sec)
        if tsc_rep.get("status") == "MISSING_RUNTIME":
            return tsc_rep
        findings = list(tsc_rep.get("findings") or []) + findings
    return {
        "provider": "ts_semantic",
        "engine": "ts_heuristic_4hop",
        "status": "FAIL" if findings else "PASS",
        "findings": findings,
        "scanned_files": len(js_ts_files),
    }


def _scan_py_symtable_closure_taint(root: Path, py_files: list[Path]) -> list[dict[str, Any]]:
    import ast

    findings: list[dict[str, Any]] = []
    for fp in py_files:
        text, enc_err = gate_common.read_source_safely(fp)
        if text is None or enc_err:
            continue
        rel = fp.relative_to(root).as_posix()
        try:
            st_root = symtable.symtable(text, rel, "exec")
            tree = gate_common.parse_python_ast(text, rel)
        except SyntaxError:
            continue

        free_in_children: set[str] = set()
        for child in st_root.get_children():
            if child.get_type() == "function":
                for sub in child.get_children():
                    if sub.get_type() == "function":
                        free_in_children.update(sub.get_frees())
        if not free_in_children:
            continue

        tainted_outer: dict[str, int] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.JoinedStr):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id in free_in_children:
                        tainted_outer[tgt.id] = node.lineno
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"execute", "executemany"}
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id in tainted_outer
            ):
                var_name = node.args[0].id
                src_ln = tainted_outer[var_name]
                findings.append(
                    {
                        "gate": "semantic:py_semantic",
                        "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                        "severity": "error",
                        "file": rel,
                        "line": node.lineno,
                        "message": f"Closure-captured SQL variable '{var_name}' in execute()",
                        "detail": f"Closure-captured SQL variable '{var_name}' in execute()",
                        "trace": [
                            {
                                "role": "source",
                                "file": rel,
                                "line": src_ln,
                                "symbol": var_name,
                                "detail": "outer scope f-string",
                            },
                            {
                                "role": "propagator",
                                "file": rel,
                                "line": src_ln,
                                "symbol": var_name,
                                "detail": "symtable free-var capture",
                            },
                            {
                                "role": "sink",
                                "file": rel,
                                "line": node.lineno,
                                "symbol": var_name,
                                "detail": f"execute({var_name})",
                            },
                        ],
                    }
                )
    return findings


_TAINT_SOURCE_RE = re.compile(
    r"\b(?:request|req)\.(?:args|form|json|values|query_params|path_params|body)"
    r"|\binput\s*\(|\bsys\.argv\b"
)


def _node_is_tainted(node: ast.AST, tainted_vars: set[str], src_text: str) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in tainted_vars:
            return True
        if (
            isinstance(sub, ast.Attribute)
            and isinstance(sub.value, ast.Name)
            and f"{sub.value.id}.{sub.attr}" in tainted_vars
        ):
            return True
    seg = ast.get_source_segment(src_text, node) or ""
    return bool(_TAINT_SOURCE_RE.search(seg))


def _scan_py_interprocedural_taint(
    root: Path, py_files: list[Path], *, max_hops: int = 4
) -> list[dict[str, Any]]:
    fn_defs: dict[str, list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, str]]] = {}
    for fp in py_files:
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
            tree = gate_common.parse_python_ast(text, fp.name)
        except (OSError, SyntaxError):
            continue
        rel = fp.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_defs.setdefault(node.name, []).append((rel, node, text))

    tainted_params: dict[tuple[str, str, int], dict[str, list[dict[str, Any]]]] = {}
    for _name, defs in fn_defs.items():
        for rel, fn, text in defs:
            local_taint: dict[str, list[dict[str, Any]]] = {}
            for dec in fn.decorator_list:
                d_txt = ast.get_source_segment(text, dec) or ""
                if re.search(r"\b(?:app|router)\.(?:get|post|put|patch|delete)\b", d_txt):
                    for arg in list(fn.args.args) + list(fn.args.kwonlyargs):
                        if arg.arg not in {"self", "cls", "db", "cur", "conn", "session"}:
                            local_taint[arg.arg] = [
                                {
                                    "role": "source",
                                    "file": rel,
                                    "line": fn.lineno,
                                    "symbol": arg.arg,
                                    "detail": f"route handler parameter '{arg.arg}'",
                                }
                            ]
                    for default in list(fn.args.defaults) + list(fn.args.kw_defaults):
                        if isinstance(default, ast.Call):
                            dep_nm = (
                                default.func.id
                                if isinstance(default.func, ast.Name)
                                else (
                                    default.func.attr
                                    if isinstance(default.func, ast.Attribute)
                                    else ""
                                )
                            )
                            if dep_nm == "Depends" and default.args:
                                fn_arg = default.args[0]
                                dep_target = (
                                    fn_arg.id
                                    if isinstance(fn_arg, ast.Name)
                                    else (
                                        fn_arg.attr
                                        if isinstance(fn_arg, ast.Attribute)
                                        else ""
                                    )
                                )
                                for d_rel, d_fn, _d_txt in fn_defs.get(dep_target, []):
                                    d_key = (d_rel, d_fn.name, d_fn.lineno)
                                    bucket = tainted_params.setdefault(d_key, {})
                                    skip_args = {"self", "cls", "db", "cur", "conn", "session"}
                                    for d_arg in d_fn.args.args:
                                        if d_arg.arg not in skip_args:
                                            dep_msg = f"FastAPI Depends({dep_target}) param"
                                            bucket.setdefault(
                                                d_arg.arg,
                                                [
                                                    {
                                                        "role": "source",
                                                        "file": rel,
                                                        "line": fn.lineno,
                                                        "symbol": d_arg.arg,
                                                        "detail": dep_msg,
                                                    }
                                                ],
                                            )
            for stmt in ast.walk(fn):
                if isinstance(stmt, ast.Assign):
                    if _node_is_tainted(stmt.value, set(local_taint), text):
                        for tgt in stmt.targets:
                            t_sym = (
                                tgt.id
                                if isinstance(tgt, ast.Name)
                                else (
                                    f"{tgt.value.id}.{tgt.attr}"
                                    if isinstance(tgt, ast.Attribute)
                                    and isinstance(tgt.value, ast.Name)
                                    else ""
                                )
                            )
                            if t_sym:
                                local_taint.setdefault(
                                    t_sym,
                                    [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": t_sym,
                                            "detail": "tainted assignment",
                                        }
                                    ],
                                )
                elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                    for item in stmt.items:
                        if _node_is_tainted(item.context_expr, set(local_taint), text):
                            if isinstance(item.optional_vars, ast.Name):
                                local_taint.setdefault(
                                    item.optional_vars.id,
                                    [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": item.optional_vars.id,
                                            "detail": "tainted with-as binding",
                                        }
                                    ],
                                )
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                cname = (
                    call.func.id
                    if isinstance(call.func, ast.Name)
                    else (call.func.attr if isinstance(call.func, ast.Attribute) else "")
                )
                if not cname or cname not in fn_defs:
                    continue
                for idx, arg in enumerate(call.args):
                    if _node_is_tainted(arg, set(local_taint), text):
                        for c_rel, c_fn, _c_txt in fn_defs[cname]:
                            if idx < len(c_fn.args.args):
                                p_name = c_fn.args.args[idx].arg
                                c_key = (c_rel, c_fn.name, c_fn.lineno)
                                bucket = tainted_params.setdefault(c_key, {})
                                if p_name not in bucket:
                                    bucket[p_name] = [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": call.lineno,
                                            "symbol": cname,
                                            "detail": f"tainted arg passed to {cname}({p_name})",
                                        }
                                    ]

    for _hop in range(max_hops):
        changed = False
        for _name, defs in fn_defs.items():
            for rel, fn, text in defs:
                fkey = (rel, fn.name, fn.lineno)
                seed = dict(tainted_params.get(fkey) or {})
                if not seed:
                    continue
                for stmt in ast.walk(fn):
                    if isinstance(stmt, ast.Assign):
                        if _node_is_tainted(stmt.value, set(seed), text):
                            for tgt in stmt.targets:
                                if isinstance(tgt, ast.Name) and tgt.id not in seed:
                                    first_trace = next(iter(seed.values()))
                                    seed[tgt.id] = first_trace + [
                                        {
                                            "role": "propagator",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": tgt.id,
                                            "detail": f"assigned from tainted param in {fn.name}",
                                        }
                                    ]
                for call in ast.walk(fn):
                    if not isinstance(call, ast.Call):
                        continue
                    cname = (
                        call.func.id
                        if isinstance(call.func, ast.Name)
                        else (call.func.attr if isinstance(call.func, ast.Attribute) else "")
                    )
                    if not cname or cname not in fn_defs:
                        continue
                    for idx, arg in enumerate(call.args):
                        if _node_is_tainted(arg, set(seed), text):
                            for c_rel, c_fn, _c_txt in fn_defs[cname]:
                                if idx < len(c_fn.args.args):
                                    p_name = c_fn.args.args[idx].arg
                                    c_key = (c_rel, c_fn.name, c_fn.lineno)
                                    bucket = tainted_params.setdefault(c_key, {})
                                    if p_name not in bucket:
                                        first_trace = next(iter(seed.values()))
                                        bucket[p_name] = first_trace + [
                                            {
                                                "role": "propagator",
                                                "file": rel,
                                                "line": call.lineno,
                                                "symbol": cname,
                                                "detail": f"forwarded to {cname}({p_name})",
                                            }
                                        ]
                                        changed = True
        if not changed:
            break

    findings: list[dict[str, Any]] = []
    seen_sinks: set[tuple[str, int]] = set()
    for _name, defs in fn_defs.items():
        for rel, fn, text in defs:
            fkey = (rel, fn.name, fn.lineno)
            seed = dict(tainted_params.get(fkey) or {})
            if not seed:
                continue
            for stmt in ast.walk(fn):
                if isinstance(stmt, ast.Assign) and _node_is_tainted(stmt.value, set(seed), text):
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name) and tgt.id not in seed:
                            seed[tgt.id] = next(iter(seed.values()))
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                sink_name = ""
                if (
                    isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"execute", "executemany", "system", "popen"}
                ):
                    sink_name = call.func.attr
                elif isinstance(call.func, ast.Name) and call.func.id in {"eval", "exec"}:
                    sink_name = call.func.id
                if not sink_name or not call.args:
                    continue
                if _node_is_tainted(call.args[0], set(seed), text):
                    sk = (rel, call.lineno)
                    if sk in seen_sinks:
                        continue
                    seen_sinks.add(sk)
                    trace = list(next(iter(seed.values()))) + [
                        {
                            "role": "sink",
                            "file": rel,
                            "line": call.lineno,
                            "symbol": sink_name,
                            "detail": f"tainted argument reaches {sink_name}()",
                        }
                    ]
                    findings.append(
                        {
                            "gate": "semantic:py_semantic",
                            "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                            "severity": "error",
                            "file": rel,
                            "line": call.lineno,
                            "message": (
                                f"Inter-procedural tainted flow ({len(trace) - 1} hops) "
                                f"reaches {sink_name}() in {fn.name}()"
                            ),
                            "detail": f"Inter-procedural taint reaches {sink_name}()",
                            "trace": trace,
                        }
                    )
    return findings


def run_py_semantic_provider(
    root: Path,
    *,
    timeout_sec: int = 25,
    require_pyright: bool = False,
) -> dict[str, Any]:
    py_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", ".venv", "venv", "__pycache__"})
        if p.suffix.lower() == ".py"
    ]
    if not py_files:
        return {
            "provider": "py_semantic",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .py files found",
        }
    venv_pyr = root / ".venv" / ("Scripts" if os.name == "nt" else "bin") / (
        "pyright.exe" if os.name == "nt" else "pyright"
    )
    pyr_bin = str(venv_pyr) if venv_pyr.is_file() else shutil.which("pyright")
    if pyr_bin:
        try:
            proc = subprocess.run(
                [pyr_bin, "--outputjson"],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
            payload = json.loads(proc.stdout or "{}")
            findings: list[dict[str, Any]] = []
            for diag in payload.get("generalDiagnostics", []):
                if diag.get("severity") != "error":
                    continue
                fpath = str(diag.get("file") or "")
                rng = diag.get("range") or {}
                ln = int((rng.get("start") or {}).get("line", 0)) + 1
                msg = str(diag.get("message") or "")
                rule = str(diag.get("rule") or "PYRIGHT_ERROR")
                findings.append(
                    {
                        "gate": "semantic:py_semantic",
                        "rule_id": f"SEMANTIC_{rule}",
                        "severity": "error",
                        "file": fpath.replace("\\", "/"),
                        "line": ln,
                        "message": msg,
                        "detail": msg,
                        "trace": [
                            {
                                "role": "type_check",
                                "file": fpath.replace("\\", "/"),
                                "line": ln,
                                "symbol": rule,
                                "detail": msg,
                            }
                        ],
                    }
                )
            return {
                "provider": "py_semantic",
                "engine": "pyright",
                "status": "FAIL" if findings else "PASS",
                "findings": findings,
                "scanned_files": len(py_files),
            }
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            return {
                "provider": "py_semantic",
                "status": "ERROR",
                "findings": [],
                "detail": str(exc),
            }

    if require_pyright:
        return {
            "provider": "py_semantic",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "pyright not found on PATH",
        }

    sym_findings = _scan_py_symtable_closure_taint(root, py_files)
    ip_findings = _scan_py_interprocedural_taint(root, py_files)
    all_py = sym_findings + ip_findings
    return {
        "provider": "py_semantic",
        "engine": "symtable+interproc",
        "status": "FAIL" if all_py else "PASS",
        "findings": all_py,
        "scanned_files": len(py_files),
    }


def run_all_semantic_providers(
    root: Path,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> dict[str, Any]:
    if os.environ.get("DEV_SKILLS_NO_SEMANTIC") == "1":
        return {
            "status": "SKIPPED_DISABLED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    runners = (
        ("go_types", run_go_types_provider),
        ("ts_compiler", run_ts_compiler_provider),
        ("ts_semantic", run_ts_semantic_provider),
        ("py_semantic", run_py_semantic_provider),
    )
    providers_out: dict[str, Any] = {}
    findings: list[dict[str, Any]] = []
    failures: list[str] = []
    partial_engines: list[str] = []

    for pname, fn in runners:
        policy = resolve_provider_policy(pname, repo_cfg, strict_semantic=strict_semantic)
        if policy == "skip":
            continue
        res = fn(root)
        st = str(res.get("status") or "ERROR")
        providers_out[pname] = {"status": st, "policy": policy, "detail": res.get("detail", "")}
        p_findings = list(res.get("findings") or [])
        findings.extend(p_findings)
        if st in {"MISSING_RUNTIME", "ERROR"}:
            if policy == "block":
                failures.append(f"semantic:{pname}: {st} ({res.get('detail', '')})")
            elif policy == "partial":
                partial_engines.append(f"semantic:{pname}:{st}")
        elif p_findings:
            failures.append(f"semantic:{pname}: {len(p_findings)} finding(s)")

    if not providers_out:
        return {
            "status": "SKIPPED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    return {
        "status": "FAIL" if failures else ("PARTIAL_PASS" if partial_engines else "PASS"),
        "providers": providers_out,
        "findings": findings,
        "failures": failures,
        "partial_engines": partial_engines,
    }
