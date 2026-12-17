from __future__ import annotations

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
