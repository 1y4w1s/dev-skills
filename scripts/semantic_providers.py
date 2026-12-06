from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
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
	"strings"
)

type finding struct {
	RuleID   string `json:"rule_id"`
	Severity string `json:"severity"`
	File     string `json:"file"`
	Line     int    `json:"line"`
	Detail   string `json:"detail"`
	TypeInfo string `json:"type_info"`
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
									if _, isLit := call.Args[qIdx].(*ast.BasicLit); !isLit {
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
            findings.append(
                {
                    "gate": "semantic:go_types",
                    "rule_id": rid,
                    "severity": str(item.get("severity") or "error"),
                    "file": rel,
                    "line": ln,
                    "message": detail,
                    "detail": detail,
                    "trace": [
                        {
                            "role": "type_check",
                            "file": rel,
                            "line": ln,
                            "symbol": tinfo,
                            "detail": detail,
                        }
                    ],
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
    if os.environ.get("DEV_SKILLS_NO_SEMANTIC") == "1":
        return {
            "status": "SKIPPED_DISABLED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    policy = resolve_provider_policy("go_types", repo_cfg, strict_semantic=strict_semantic)
    if policy == "skip":
        return {
            "status": "SKIPPED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    res = run_go_types_provider(root)
    st = str(res.get("status") or "ERROR")
    failures: list[str] = []
    partial_engines: list[str] = []
    findings: list[dict[str, Any]] = list(res.get("findings") or [])
    if st in {"MISSING_RUNTIME", "ERROR"}:
        if policy == "block":
            failures.append(f"semantic:go_types: {st} ({res.get('detail', '')})")
        elif policy == "partial":
            partial_engines.append(f"semantic:go_types:{st}")
    elif findings:
        failures.append(f"semantic:go_types: {len(findings)} finding(s)")
    return {
        "status": "FAIL" if failures else ("PARTIAL_PASS" if partial_engines else "PASS"),
        "providers": {
            "go_types": {"status": st, "policy": policy, "detail": res.get("detail", "")}
        },
        "findings": findings,
        "failures": failures,
        "partial_engines": partial_engines,
    }
