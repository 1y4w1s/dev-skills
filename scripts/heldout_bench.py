from __future__ import annotations

import argparse
import json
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
class HeldOutCase:
    case_id: str
    lang: str
    gate: str
    expected_fail: bool
    files: dict[str, str]


def build_heldout_cases() -> list[HeldOutCase]:
    return [
        HeldOutCase("ho-ts-sec-bola-missing", "typescript", "sec", True, {
            "routes/orders.ts": (
                "export function mount(router: any) {\n"
                "  router.get('/orders/:orderId', async (req: any, res: any) => {\n"
                "    return res.json({ id: req.params.orderId });\n"
                "  });\n}\n"
            ),
        }),
        HeldOutCase("ho-ts-sec-bola-crossfile-ok", "typescript", "sec", False, {
            "auth/ownership.ts": (
                "export function ensureTenantOwner(actorId: string, ownerId: string) {\n"
                "  if (actorId !== ownerId) throw new Error('403 Forbidden');\n}\n"
            ),
            "routes/orders.ts": (
                "import { ensureTenantOwner } from '../auth/ownership';\n"
                "export function mount(router: any) {\n"
                "  router.get('/orders/:orderId', async (req: any, res: any) => {\n"
                "    ensureTenantOwner(req.actor, req.params.orderId);\n"
                "    return res.json({ id: req.params.orderId });\n"
                "  });\n}\n"
            ),
        }),
        HeldOutCase("ho-ts-nestjs-bola-missing", "typescript", "sec", True, {
            "items.controller.ts": (
                "@Controller('items')\nexport class ItemsController {\n"
                "  @Get(':itemId')\n"
                "  findOne(itemId: string) { return { itemId }; }\n}\n"
            ),
        }),
        HeldOutCase("ho-ts-nestjs-crossfile-ok", "typescript", "sec", False, {
            "guards.ts": (
                "export function assertOrgAccess(tenantId: string) {\n"
                "  if (!tenantId) throw new ForbiddenException('no tenant');\n}\n"
            ),
            "items.controller.ts": (
                "import { assertOrgAccess } from './guards';\n"
                "@Controller('items')\nexport class ItemsController {\n"
                "  @Get(':itemId')\n"
                "  findOne(itemId: string) {\n"
                "    assertOrgAccess(itemId);\n"
                "    return { itemId };\n  }\n}\n"
            ),
        }),
        HeldOutCase("ho-ts-be-cross-n1", "typescript", "be", True, {
            "repo/profile.ts": (
                "export async function loadProfile(db: any, id: string) {\n"
                "  return await db.query('SELECT * FROM p WHERE id=$1', [id]);\n}\n"
            ),
            "svc/batch.ts": (
                "import { loadProfile } from '../repo/profile';\n"
                "export async function hydrate(db: any, ids: string[]) {\n"
                "  for (const id of ids) { await loadProfile(db, id); }\n}\n"
            ),
        }),
        HeldOutCase("ho-ts-be-retry-clean", "typescript", "be", False, {
            "client.ts": (
                "export async function postWithRetry(url: string) {\n"
                "  for (let attempt = 0; attempt < 3; attempt++) {\n"
                "    const r = await fetch(url, { signal: AbortSignal.timeout(2000) });\n"
                "    if (r.ok) return r;\n  }\n}\n"
            ),
        }),
        HeldOutCase("ho-py-sec-sqli-tainted", "python", "sec", True, {
            "dao.py": (
                "def find_user(cur, email: str):\n"
                "    return cur.execute(f\"SELECT * FROM users WHERE email='{email}'\")\n"
            ),
        }),
        HeldOutCase("ho-py-sec-sqli-int-clean", "python", "sec", False, {
            "dao.py": (
                "def page(cur, raw_limit: str):\n"
                "    lim = int(raw_limit)\n"
                "    return cur.execute(f'SELECT id FROM users LIMIT {lim}')\n"
            ),
        }),
        HeldOutCase("ho-py-sec-baseline-name-clean", "python", "sec", False, {
            "cmp.py": (
                "def keep(baseline_tag: str, cur, raw: str) -> None:\n"
                "    if baseline_tag:\n"
                "        cur.execute('SELECT 1 WHERE tag=?', (raw,))\n"
            ),
        }),
        HeldOutCase("ho-py-be-2hop-n1", "python", "be", True, {
            "store.py": "def read_row(cur, k): return cur.execute('SELECT 1', (k,))\n",
            "mid.py": "from store import read_row\ndef get_one(cur, k): return read_row(cur, k)\n",
            "api.py": (
                "from mid import get_one\n"
                "def many(cur, ks):\n    return [get_one(cur, k) for k in ks]\n"
            ),
        }),
        HeldOutCase("ho-py-be-retry-clean", "python", "be", False, {
            "fetcher.py": (
                "import requests\n"
                "def call(u: str):\n"
                "    for retry in range(3):\n"
                "        r = requests.get(u, timeout=3)\n"
                "        if r.ok: return r\n"
            ),
        }),
        HeldOutCase("ho-alembic-empty-downgrade", "python", "heavy_pg", True, {
            "alembic/versions/001_init.py": (
                "def upgrade():\n    op.create_table('t')\n"
                "def downgrade():\n    pass\n"
            ),
        }),
        HeldOutCase("ho-alembic-valid-downgrade", "python", "heavy_pg", False, {
            "alembic/versions/001_init.py": (
                "def upgrade():\n    op.create_table('t')\n"
                "def downgrade():\n    op.drop_table('t')\n"
            ),
        }),
        HeldOutCase("ho-prisma-pg-valid", "sql", "heavy_pg", False, {
            "prisma/migrations/20260101_init/migration.sql": (
                "CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL);\n"
            ),
        }),
        HeldOutCase("ho-prisma-sqlite-invalid", "sql", "heavy_pg", True, {
            "prisma/migrations/20260101_init/migration.sql": (
                "CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT);\n"
            ),
        }),
        HeldOutCase("ho-go-loop-goroutine", "go", "be", True, {
            "worker.go": (
                "package main\nfunc run(xs []int) {\n"
                "  for _, x := range xs { go func(v int) { _ = v }(x) }\n}\n"
            ),
        }),
        HeldOutCase("ho-go-clean-client", "go", "be", False, {
            "worker.go": (
                "package main\nimport (\"net/http\"; \"time\")\n"
                "var c = &http.Client{Timeout: 5 * time.Second}\n"
            ),
        }),
        HeldOutCase("ho-rust-unwrap-prod", "rust", "be", True, {
            "src/lib.rs": "pub fn parse(v: Option<i32>) -> i32 { v.unwrap() }\n",
        }),
        HeldOutCase("ho-rust-cfg-test-clean", "rust", "be", False, {
            "src/lib.rs": (
                "pub fn ok(v: Option<i32>) -> i32 { v.unwrap_or(0) }\n"
                "#[cfg(test)]\nmod tests { fn t() { let _ = Some(1).unwrap(); } }\n"
            ),
        }),
        HeldOutCase("ho-doc-broken-call-args", "markdown", "doc", True, {
            "src/m.py": "def compute(x: int) -> int: return x + 1\n",
            "docs/INDEX.md": "# Index\n- [M](m.md)\n",
            "docs/m.md": (
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/m.py]\n---\n# M\nCalls `missing_api(a, b)`.\n"
            ),
        }),
        HeldOutCase("ho-doc-valid-call-args", "markdown", "doc", False, {
            "src/m.py": "def compute(x: int) -> int: return x + 1\n",
            "docs/INDEX.md": "# Index\n- [M](m.md)\n",
            "docs/m.md": (
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/m.py]\n---\n# M\nCalls `compute(1)`.\n"
            ),
        }),
        HeldOutCase("ho-py-readyz-spoof", "python", "heavy_readyz", True, {
            "health.py": "@app.get('/readyz')\ndef readyz(): return {'ok': str(1)}\n",
        }),
        HeldOutCase("ho-py-livez-clean", "python", "heavy_readyz", False, {
            "health.py": (
                "@app.get('/health/live')\ndef live(): return {'ok': True}\n"
                "@app.get('/readyz')\ndef readyz(db):\n"
                "    db.execute('SELECT 1')\n    return {'ok': True}\n"
            ),
        }),
        HeldOutCase("ho-sql-drop-table", "sql", "db", True, {
            "cleanup.sql": "DROP TABLE sessions;\n",
        }),
    ]


def _eval_case(c: HeldOutCase) -> tuple[bool, float]:
    import be_gate
    import db_gate
    import doc_gate
    import heavy_sandbox
    import sec_gate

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
        elif c.gate == "heavy_readyz":
            failed = heavy_sandbox.run_readyz_fault_probe(base)["status"] == "FAIL"
        else:
            failed = heavy_sandbox.run_pg_migration_replay(base)["status"] == "FAIL"
    return failed, round((time.perf_counter() - t0) * 1000.0, 2)


def run_heldout() -> dict[str, Any]:
    import ablation_bench

    cases = build_heldout_cases()
    tp = fp = tn = fn = 0
    rows: list[dict[str, Any]] = []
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
        rows.append({
            "id": c.case_id, "lang": c.lang,
            "expected_fail": c.expected_fail, "got_fail": got_fail, "ms": ms,
        })
    baseline = ablation_bench._measure_ruff_baseline(cases)  # type: ignore[arg-type]
    return {
        "total_cases": len(cases),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "recall": round(tp / max(1, tp + fn), 4),
        "precision": round(tp / max(1, tp + fp), 4),
        "fpr": round(fp / max(1, fp + tn), 4),
        "baseline_tool": baseline["tool"],
        "baseline_recall": baseline["recall"],
        "baseline_precision": baseline["precision"],
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="heldout_bench")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args(argv)
    rep = run_heldout()
    if args.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(
            f"[HELDOUT] {rep['total_cases']} cases: TP={rep['tp']} FP={rep['fp']} "
            f"TN={rep['tn']} FN={rep['fn']} recall={rep['recall']} "
            f"precision={rep['precision']} (ruff recall={rep['baseline_recall']})"
        )
    return 0 if rep["fn"] == 0 and rep["fp"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
