from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))



@dataclass
class BenchCase:
    case_id: str
    lang: str
    gate: str
    expected_fail: bool
    files: dict[str, str]


def build_cases() -> list[BenchCase]:
    return [
        BenchCase("py-sec-sqli", "python", "sec", True, {
            "app.py": "def q(cur, uid):\n    cur.execute(f'SELECT * FROM u WHERE id={uid}')\n"}),
        BenchCase("py-sec-shell", "python", "sec", True, {
            "app.py": "import subprocess\ndef run(c): subprocess.run(c, shell=True)\n"}),
        BenchCase("py-sec-pickle", "python", "sec", True, {
            "app.py": "import pickle\ndef load(b): return pickle.loads(b)\n"}),
        BenchCase("py-sec-allowlist", "python", "sec", True, {
            "app.py": "def ok(path: str): return path.startswith('/health')\n"}),
        BenchCase("py-sec-bola", "python", "sec", True, {
            "app.py": "@app.get('/items/{item_id}')\ndef get_i(item_id: str): return item_id\n"}),
        BenchCase("py-sec-jwt-eq", "python", "sec", True, {
            "app.py": (
                "def chk(hmac_digest: str, expected_sig: str):\n"
                "    return hmac_digest == expected_sig\n"
            )
        }),
        BenchCase("py-be-timeout", "python", "be", True, {
            "app.py": "import requests\nrequests.get('https://a.test')\n"}),
        BenchCase("py-be-except", "python", "be", True, {
            "app.py": "def f():\n    try: return 1\n    except Exception: return None\n"}),
        BenchCase("py-be-mutable-arg", "python", "be", True, {
            "app.py": "def f(items=[]): return items\n"}),
        BenchCase("py-be-cross-n1", "python", "be", True, {
            "db.py": "def fetch(cur, u): return cur.execute('SELECT 1', (u,))\n",
            "svc.py": (
                "from db import fetch\n"
                "def run(cur, ids):\n    for u in ids: fetch(cur, u)\n"
            )
        }),
        BenchCase("sql-db-drop", "sql", "db", True, {
            "mig.sql": "DROP TABLE users;\n"}),
        BenchCase("sql-db-select-star", "sql", "db", True, {
            "q.sql": "SELECT * FROM orders;\n"}),
        BenchCase("ts-sec-eval", "typescript", "sec", True, {
            "app.ts": "export function f(x: string) { return eval(x); }\n"}),
        BenchCase("ts-sec-allowlist", "typescript", "sec", True, {
            "app.ts": "const ALLOWED_TOOLS = ['*'];\n"}),
        BenchCase("ts-sec-cmd", "typescript", "sec", True, {
            "app.ts": (
                "import { execSync } from 'child_process';\n"
                "export const f = (c: string) => execSync(c);\n"
            )
        }),
        BenchCase("ts-be-n1", "typescript", "be", True, {
            "app.ts": (
                "async function f(xs: string[]) {\n"
                "    for (const x of xs) { await fetch(x); }\n}\n"
            )
        }),
        BenchCase("go-be-err", "go", "be", True, {
            "main.go": (
                'package main\n'
                'import "net/http"\n'
                'func f() { http.Get("https://a.test") }\n'
            )
        }),
        BenchCase("rs-be-unwrap", "rust", "be", True, {
            "lib.rs": "pub fn f(x: Option<i32>) -> i32 { x.unwrap() }\n"}),
        BenchCase("md-doc-symbol", "markdown", "doc", True, {
            "src/a.py": "def real_fn(): return 1\n",
            "docs/INDEX.md": "# Index\n- [A](a.md)\n",
            "docs/a.md": (
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/a.py]\n---\n# A\nCalls `ghost_fn()`.\n"
            )
        }),
        BenchCase("py-heavy-readyz", "python", "heavy_readyz", True, {
            "health.py": "@app.get('/readyz')\ndef readyz(): return {'status': 'ok'}\n"}),
        BenchCase("py-sec-clean-digest", "python", "sec", False, {
            "app.py": "def ok(a_digest: str, b_digest: str): return a_digest == b_digest\n"}),
        BenchCase("py-sec-clean-sqla", "python", "sec", False, {
            "app.py": "def ok(sqla, c): return sqla.extract('epoch', c)\n"}),
        BenchCase("py-sec-clean-bola", "python", "sec", False, {
            "guards.py": (
                "def check_rec(actor_id: str):\n"
                "    if not actor_id: raise PermissionError()\n"
            ),
            "routes.py": (
                "from guards import check_rec\n@app.get('/items/{item_id}')\n"
                "def get_i(item_id: str):\n    check_rec(item_id)\n    return item_id\n"
            )
        }),
        BenchCase("py-sec-clean-health", "python", "sec", False, {
            "app.py": "def ok(p: str): return p == '/health' or p.startswith('/health/')\n"}),
        BenchCase("py-be-clean-timeout", "python", "be", False, {
            "app.py": "import requests\nrequests.get('https://a.test', timeout=5)\n"}),
        BenchCase("py-be-clean-dictget", "python", "be", False, {
            "cfg.py": "def val(d): return d.get('k')\n",
            "svc.py": "from cfg import val\ndef run(items):\n    for x in items: val(x)\n"}),
        BenchCase("ts-sec-clean", "typescript", "sec", False, {
            "app.ts": "export function ok(s: string) { return ['read'].includes(s); }\n"}),
        BenchCase("ts-be-clean", "typescript", "be", False, {
            "app.ts": (
                "async function ok(xs: string[]) {\n"
                "    return Promise.all(xs.map((i) => "
                "fetch(i, { signal: AbortSignal.timeout(5000) })));\n}\n"
            )
        }),
        BenchCase("sql-db-clean", "sql", "db", False, {
            "q.sql": "SELECT id, name FROM users WHERE id = $1;\n"}),
        BenchCase("md-doc-clean", "markdown", "doc", False, {
            "src/a.py": "def real_fn(): return 1\n",
            "docs/INDEX.md": "# Index\n- [A](a.md)\n",
            "docs/a.md": (
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/a.py]\n---\n# A\nCalls `real_fn()`.\n"
            )
        }),
        BenchCase("py-heavy-clean-readyz", "python", "heavy_readyz", False, {
            "health.py": (
                "@app.get('/readyz')\ndef readyz(db):\n"
                "    db.execute('SELECT 1')\n    return {'status': 'ok'}\n"
            )
        }),
        BenchCase("py-heavy-clean-pg", "sql", "heavy_pg", False, {
            "migrations/001.sql": "CREATE TABLE t (id INTEGER PRIMARY KEY);\n"}),
        BenchCase("sql-heavy-bad-pg", "sql", "heavy_pg", True, {
            "migrations/001.sql": "DROP TABLE missing_users;\n"}),
        BenchCase("ui-nowrap-bad", "css", "ui", True, {
            "a.css": ".pill { white-space: nowrap; }\n"}),
        BenchCase("ui-nowrap-clean", "css", "ui", False, {
            "a.css": (
                ".pill { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }\n"
            ),
        }),
        BenchCase("ai-call-unbounded", "python", "ai", True, {
            "rag.py": (
                "def ask(client, q):\n"
                "    return client.chat.completions.create(\n"
                "        model='gpt-4', messages=[{'role': 'user', 'content': q}]\n"
                "    )\n"
            ),
        }),
        BenchCase("ai-clean", "python", "ai", False, {
            "rag.py": "def ok(x: int) -> int: return x + 1\n"}),
        BenchCase("rel-docker-latest", "docker", "rel", True, {
            "Dockerfile": "FROM python:latest\n"}),
        BenchCase("rel-clean", "docker", "rel", False, {
            "Dockerfile": "FROM python:3.11-slim\nHEALTHCHECK CMD true\nUSER app\n"}),
        BenchCase("test-trivial-bad", "python", "test", True, {
            "test_a.py": "def test_ok():\n    assert True\n"}),
        BenchCase("test-clean", "python", "test", False, {
            "test_a.py": "def test_ok():\n    assert 1 + 2 == 3\n"}),
        BenchCase("sec-go-bola-bad", "go", "sec", True, {
            "routes.go": (
                "package main\nfunc s(r *Router) {\n"
                '    r.DELETE("/items/:id", func(c *Context) { db.Delete(c.Param("id")) })\n'
                "}\n"
            ),
        }),
        BenchCase("sec-go-bola-ok", "go", "sec", False, {
            "auth.go": (
                "package main\nfunc verifyOwner(actor_id string) int {\n"
                '    if actor_id == "" { return 403 }\n    return 200\n}\n'
            ),
            "routes.go": (
                "package main\nfunc s(r *Router) {\n"
                '    r.GET("/items/:id", func(c *Context) { verifyOwner(c.Param("id")) })\n'
                "}\n"
            ),
        }),
        BenchCase("be-rust-n1-bad", "rust", "be", True, {
            "repo.rs": 'pub fn load(p: &Pool) { sqlx::query("S").fetch_one(p); }\n',
            "svc.rs": "pub fn run(ids: Vec<i64>, p: &Pool) { for _i in ids { load(p); } }\n",
        }),
        BenchCase("be-rust-ok", "rust", "be", False, {
            "svc.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
        }),
        BenchCase("sec-java-bola-bad", "java", "sec", True, {
            "Ctrl.java": (
                "public class Ctrl {\n"
                '    @DeleteMapping("/orders/{id}")\n'
                "    public void del(String id) { repo.deleteById(id); }\n"
                "}\n"
            ),
        }),
        BenchCase("sec-java-bola-ok", "java", "sec", False, {
            "Auth.java": (
                "public class Auth {\n"
                "    public void verifyOwner(String actor_id) {\n"
                '        if (actor_id == null) { throw new AccessDeniedException("no"); }\n'
                "    }\n}\n"
            ),
            "Ctrl.java": (
                "public class Ctrl {\n"
                '    @GetMapping("/orders/{id}")\n'
                "    public String get(String id) { verifyOwner(id); return id; }\n"
                "}\n"
            ),
        }),
    ]


def _eval_case(c: BenchCase) -> tuple[bool, float]:
    import ai_gate
    import be_gate
    import db_gate
    import doc_gate
    import heavy_sandbox
    import rel_gate
    import sec_gate
    import test_gate
    import ui_gate
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for rel, content in c.files.items():
            fp = base / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        if c.gate == "sec":
            failed = sec_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "be":
            failed = be_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "db":
            failed = db_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "doc":
            failed = bool(doc_gate.check_repo(base, lang="en"))
        elif c.gate == "ui":
            failed = ui_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "ai":
            failed = ai_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "rel":
            failed = rel_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "test":
            failed = test_gate.check_path_report(base, lang="en").status == "FAIL"
        elif c.gate == "heavy_readyz":
            failed = heavy_sandbox.run_readyz_fault_probe(base)["status"] == "FAIL"
        else:
            failed = heavy_sandbox.run_pg_migration_replay(base)["status"] == "FAIL"
    return failed, round((time.perf_counter() - t0) * 1000.0, 2)


def _measure_ruff_baseline(cases: list[BenchCase]) -> dict[str, Any]:
    cmd_base = [shutil.which("ruff")] if shutil.which("ruff") else [sys.executable, "-m", "ruff"]
    if not cmd_base[0]:
        return {"tool": "ruff (unavailable)", "recall": None, "precision": None}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for idx, c in enumerate(cases):
            cdir = base / f"c_{idx:02d}"
            for rel, content in c.files.items():
                fp = cdir / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(content, encoding="utf-8")
        try:
            proc = subprocess.run(
                [*cmd_base, "check", "--select", "E,F,S,B", "--output-format", "json", str(base)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15.0, check=False,
            )
            items = json.loads(proc.stdout) if proc.stdout.strip().startswith("[") else []
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            return {"tool": "ruff (unavailable)", "recall": None, "precision": None}
        flagged_dirs: set[str] = set()
        for it in items:
            try:
                rel_p = Path(str(it.get("filename", ""))).resolve().relative_to(base.resolve())
                if rel_p.parts:
                    flagged_dirs.add(rel_p.parts[0])
            except ValueError:
                continue
        btp = bfp = btn = bfn = 0
        for idx, c in enumerate(cases):
            got = f"c_{idx:02d}" in flagged_dirs
            if c.expected_fail and got:
                btp += 1
            elif c.expected_fail and not got:
                bfn += 1
            elif not c.expected_fail and got:
                bfp += 1
            else:
                btn += 1
        return {
            "tool": "ruff (E,F,S,B)",
            "tp": btp, "fp": bfp, "tn": btn, "fn": bfn,
            "recall": round(btp / max(1, btp + bfn), 4),
            "precision": round(btp / max(1, btp + bfp), 4),
        }


def run_benchmark() -> dict[str, Any]:
    cases = build_cases()
    tp = fp = tn = fn = 0
    rows: list[dict[str, Any]] = []
    dom_counts: dict[str, dict[str, int]] = {}
    for c in cases:
        got_fail, ms = _eval_case(c)
        if c.expected_fail and got_fail:
            tp += 1
        elif c.expected_fail and not got_fail:
            fn += 1
        elif not c.expected_fail and got_fail:
            fp += 1
        else:
            tn += 1
        dc = dom_counts.setdefault(c.gate, {"tp": 0, "fp": 0, "tn": 0, "fn": 0})
        if c.expected_fail and got_fail:
            dc["tp"] += 1
        elif c.expected_fail and not got_fail:
            dc["fn"] += 1
        elif not c.expected_fail and got_fail:
            dc["fp"] += 1
        else:
            dc["tn"] += 1
        rows.append({
            "id": c.case_id, "gate": c.gate, "lang": c.lang,
            "expected_fail": c.expected_fail, "got_fail": got_fail, "ms": ms,
        })
    recall = round(tp / max(1, tp + fn), 4)
    precision = round(tp / max(1, tp + fp), 4)
    fpr = round(fp / max(1, fp + tn), 4)
    baseline = _measure_ruff_baseline(cases)
    return {
        "total_cases": len(cases),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "recall": recall, "precision": precision, "fpr": fpr,
        "baseline_tool": baseline["tool"],
        "baseline_recall": baseline["recall"],
        "baseline_precision": baseline["precision"],
        "by_domain": {
            g: {
                **cnt,
                "recall": round(cnt["tp"] / max(1, cnt["tp"] + cnt["fn"]), 4),
                "precision": round(cnt["tp"] / max(1, cnt["tp"] + cnt["fp"]), 4),
            }
            for g, cnt in sorted(dom_counts.items())
        },
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ablation_bench")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args(argv)
    rep = run_benchmark()
    if args.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(
            f"[BENCH] {rep['total_cases']} cases: TP={rep['tp']} FP={rep['fp']} "
            f"TN={rep['tn']} FN={rep['fn']} recall={rep['recall']} precision={rep['precision']}"
        )
    return 0 if rep["fn"] == 0 and rep["fp"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

