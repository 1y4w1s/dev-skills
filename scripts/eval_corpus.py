from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ai_gate  # noqa: E402
import be_gate  # noqa: E402
import contract_gate  # noqa: E402
import db_gate  # noqa: E402
import deliver_gate  # noqa: E402
import doc_gate  # noqa: E402
import rel_gate  # noqa: E402
import sec_gate  # noqa: E402
import test_gate  # noqa: E402
import ui_gate  # noqa: E402

DEFAULT_MANIFEST_PATH = ROOT_DIR / "evals" / "corpus_manifest.json"
_GHA_PINNED_SHA = "11bd71901bbe5b1630ceea73d27597364c9af683"


def clopper_pearson_upper_95(n: int, k: int, alpha: float = 0.05) -> float:
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    if k <= 0:
        return 1.0 - (alpha ** (1.0 / n))
    lo, hi = 0.0, 1.0
    for _ in range(64):
        mid = (lo + hi) * 0.5
        tail = 0.0
        for i in range(k + 1):
            tail += math.comb(n, i) * (mid**i) * ((1.0 - mid) ** (n - i))
        if tail > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def clopper_pearson_lower_95(n: int, k: int, alpha: float = 0.05) -> float:
    if n <= 0 or k <= 0:
        return 0.0
    if k >= n:
        return alpha ** (1.0 / n)
    lo, hi = 0.0, 1.0
    for _ in range(64):
        mid = (lo + hi) * 0.5
        tail = 0.0
        for i in range(k, n + 1):
            tail += math.comb(n, i) * (mid**i) * ((1.0 - mid) ** (n - i))
        if tail > alpha:
            hi = mid
        else:
            lo = mid
    return lo


def _build_wild_negative_file(idx: int) -> tuple[str, str, str]:
    kind = idx % 10
    if kind == 0:
        return (
            f"neg_{idx:04d}/py_sql.py",
            "python",
            f"def fetch_item_{idx}(cur, item_id: int) -> list[tuple]:\n"
            f'    cur.execute("SELECT id, name FROM items WHERE id = %s", (item_id,))\n'
            "    return cur.fetchall()\n",
        )
    if kind == 1:
        return (
            f"neg_{idx:04d}/py_yaml.py",
            "python",
            "import yaml\n\n"
            f"def parse_cfg_{idx}(raw: str) -> dict:\n"
            "    data = yaml.safe_load(raw)\n"
            "    return data if isinstance(data, dict) else {}\n",
        )
    if kind == 2:
        return (
            f"neg_{idx:04d}/py_http.py",
            "python",
            "import requests\n\n"
            f"def fetch_status_{idx}(url: str) -> int:\n"
            "    resp = requests.get(url, timeout=5.0, allow_redirects=False)\n"
            "    return resp.status_code\n",
        )
    if kind == 3:
        return (
            f"neg_{idx:04d}/py_ssrf_guard.py",
            "python",
            "import ipaddress\n"
            "from urllib.parse import urlparse\n\n"
            f"def validate_target_{idx}(raw_url: str) -> str:\n"
            "    parsed = urlparse(raw_url)\n"
            '    if parsed.scheme != "https" or not parsed.hostname:\n'
            '        raise ValueError("invalid url")\n'
            "    ip = ipaddress.ip_address(parsed.hostname)\n"
            "    if ip.is_private or ip.is_loopback or ip.is_link_local:\n"
            '        raise ValueError("blocked ip")\n'
            "    return raw_url\n",
        )
    if kind == 4:
        return (
            f"neg_{idx:04d}/py_path_guard.py",
            "python",
            "from pathlib import Path\n\n"
            f"def read_safe_{idx}(root_dir: str, rel_name: str) -> str:\n"
            "    root = Path(root_dir).resolve()\n"
            "    target = (root / rel_name).resolve()\n"
            "    if not target.is_relative_to(root):\n"
            '        raise ValueError("outside root")\n'
            '    return target.read_text(encoding="utf-8")\n',
        )
    if kind == 5:
        return (
            f"neg_{idx:04d}/ts_route.ts",
            "typescript",
            f"export function mountRoute{idx}(app: any) {{\n"
            f"  app.get('/items/:itemId', async (req: any, res: any) => {{\n"
            "    if (!req.current_user || req.current_user.tenant_id !== req.params.itemId) {\n"
            "      return res.status(403).json({ error: 'forbidden' });\n"
            "    }\n"
            "    return res.json({ id: req.params.itemId });\n"
            "  });\n"
            "}\n",
        )
    if kind == 6:
        return (
            f"neg_{idx:04d}/ts_http.ts",
            "typescript",
            f"export async function callApi{idx}(endpoint: string): Promise<Response> {{\n"
            "  return await fetch(endpoint, { signal: AbortSignal.timeout(3000) });\n"
            "}\n",
        )
    if kind == 7:
        return (
            f"neg_{idx:04d}/go_client.go",
            "go",
            f"package client{idx}\n\n"
            'import (\n\t"net/http"\n\t"time"\n)\n\n'
            f"func NewClient{idx}() *http.Client {{\n"
            "\treturn &http.Client{Timeout: 5 * time.Second}\n"
            "}\n",
        )
    if kind == 8:
        return (
            f"neg_{idx:04d}/rust_parse.rs",
            "rust",
            f"pub fn parse_port_{idx}(raw: &str) -> Result<u16, std::num::ParseIntError> {{\n"
            "    raw.trim().parse::<u16>()\n"
            "}\n",
        )
    return (
        f"neg_{idx:04d}/.github/workflows/ci_{idx}.yml",
        "yaml",
        "on:\n"
        "  pull_request:\n"
        "permissions:\n"
        "  contents: read\n"
        "jobs:\n"
        "  test:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        f"      - uses: actions/checkout@{_GHA_PINNED_SHA}\n",
    )


def generate_wild_negatives(count: int = 600) -> list[dict[str, Any]]:
    return [
        {"case_id": f"wild-neg-{i:04d}", "rel_path": rel, "lang": lang, "content": src}
        for i in range(count)
        for rel, lang, src in (_build_wild_negative_file(i),)
    ]


def run_wild_negative_eval(count: int = 600) -> dict[str, Any]:
    cases = generate_wild_negatives(count)
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="dev_skills_wild_neg_") as tmp:
        root = Path(tmp)
        for case in cases:
            fp = root / case["rel_path"]
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(case["content"], encoding="utf-8")
        sec_rep = sec_gate.check_path_report(root, lang="en")
        be_rep = be_gate.check_path_report(root, lang="en")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    fp_cases: dict[str, list[dict[str, Any]]] = {}
    for gate_name, rep in (("sec_gate", sec_rep), ("be_gate", be_rep)):
        for f in rep.findings:
            rel_posix = str(f.file).replace("\\", "/").lstrip("./")
            top = rel_posix.split("/", 1)[0]
            fp_cases.setdefault(top, []).append(
                {"gate": gate_name, "rule_id": f.rule_id, "file": rel_posix, "line": f.line}
            )
    fp_count = len(fp_cases)
    n = len(cases)
    upper_95 = clopper_pearson_upper_95(n, fp_count, alpha=0.05)
    return {
        "n": n,
        "fp": fp_count,
        "fp_rate": round(fp_count / max(n, 1), 6),
        "fp_upper_95": round(upper_95, 6),
        "passes_half_percent_bound": upper_95 < 0.005,
        "elapsed_ms": elapsed_ms,
        "false_positives": fp_cases,
    }


def _run_gate_for_dir(gate_name: str, target: Path) -> list[str]:
    gate_map: dict[str, Any] = {
        "sec": sec_gate,
        "be": be_gate,
        "ui": ui_gate,
        "db": db_gate,
        "doc": doc_gate,
        "test": test_gate,
        "ai": ai_gate,
        "rel": rel_gate,
        "contract": contract_gate,
    }
    if gate_name == "doc":
        return [
            str(getattr(f, "rule_id", None) or getattr(f, "code", ""))
            for f in doc_gate.check_repo(target, lang="en")
        ]
    mod = gate_map.get(gate_name)
    if mod is None:
        raise ValueError(f"Unsupported gate in eval_corpus: {gate_name}")
    rep = mod.check_path_report(target, lang="en")
    out = [f.rule_id for f in rep.findings]
    if hasattr(rep, "warnings"):
        out.extend(w.rule_id for w in rep.warnings)
    return out


def run_cve_eval(manifest_path: Path | None = None) -> dict[str, Any]:
    path = manifest_path or DEFAULT_MANIFEST_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    freeze_date = str(data.get("rule_freeze_date") or "2026-12-01")
    cases = list(data.get("cve_cases") or [])
    results: list[dict[str, Any]] = []
    splits: dict[str, dict[str, int]] = {
        "eval": {"total": 0, "tp": 0, "fn": 0, "fixed_fp": 0},
        "regression": {"total": 0, "tp": 0, "fn": 0, "fixed_fp": 0},
    }
    for case in cases:
        cid = str(case["cve_id"])
        pub = str(case.get("published_date") or "")
        split = "eval" if pub and pub < freeze_date else "regression"
        expected = set(case.get("expected_rule_ids") or [])
        gate_name = str(case.get("gate") or "sec")
        with tempfile.TemporaryDirectory(prefix="dev_skills_cve_pos_") as tmp_pos:
            pos_dir = Path(tmp_pos)
            for rel, src in dict(case.get("files") or {}).items():
                fp = pos_dir / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(src, encoding="utf-8")
            got_pos = set(_run_gate_for_dir(gate_name, pos_dir))

        got_fixed: list[str] = []
        fixed_map = dict(case.get("fixed_files") or {})
        if fixed_map:
            with tempfile.TemporaryDirectory(prefix="dev_skills_cve_fix_") as tmp_fix:
                fix_dir = Path(tmp_fix)
                for rel, src in fixed_map.items():
                    fp = fix_dir / rel
                    fp.parent.mkdir(parents=True, exist_ok=True)
                    fp.write_text(src, encoding="utf-8")
                got_fixed = _run_gate_for_dir(gate_name, fix_dir)

        matched = expected.issubset(got_pos) and bool(expected)
        fixed_clean = len(got_fixed) == 0
        splits[split]["total"] += 1
        if matched:
            splits[split]["tp"] += 1
        else:
            splits[split]["fn"] += 1
        if not fixed_clean:
            splits[split]["fixed_fp"] += 1
        results.append(
            {
                "cve_id": cid,
                "split": split,
                "expected_rule_ids": sorted(expected),
                "matched": matched,
                "fixed_clean": fixed_clean,
                "got_pos": sorted(got_pos),
                "got_fixed": got_fixed,
            }
        )

    total = len(results)
    tp_all = sum(1 for r in results if r["matched"])
    fixed_fp_all = sum(1 for r in results if not r["fixed_clean"])
    return {
        "rule_freeze_date": freeze_date,
        "total": total,
        "tp": tp_all,
        "fn": total - tp_all,
        "fixed_fp": fixed_fp_all,
        "recall": round(tp_all / max(total, 1), 4),
        "splits": splits,
        "results": results,
    }


def _transform_rename(src: str, suffix: str) -> str:
    out = re.sub(r"\bquery_str\b", f"stmt_{suffix}", src)
    out = re.sub(r"\braw_val\b", f"payload_{suffix}", out)
    return out


def _split_imports_and_def(src: str) -> tuple[list[str], list[str]]:
    lines = src.splitlines()
    imports: list[str] = []
    rest: list[str] = []
    seen_def = False
    for ln in lines:
        if not seen_def and (ln.startswith("import ") or ln.startswith("from ") or not ln.strip()):
            imports.append(ln)
        else:
            seen_def = True
            rest.append(ln)
    return imports, rest


def _transform_dead_branch_wrap(src: str) -> str:
    imports, rest = _split_imports_and_def(src)
    if len(rest) < 2:
        return src
    header = rest[0]
    body = ["        " + ln[4:] if ln.startswith("    ") else "        " + ln for ln in rest[1:]]
    return "\n".join([*imports, header, "    if True:", *body, ""])


def _transform_extract_helper(src: str, helper_name: str) -> str:
    imports, rest = _split_imports_and_def(src)
    if len(rest) < 2:
        return src
    body = "\n".join(rest[1:])
    prefix = "\n".join(imports) + ("\n" if imports else "")
    return (
        f"{prefix}def {helper_name}(cur, raw_val):\n{body}\n\n"
        f"{rest[0]}\n    return {helper_name}(cur, raw_val)\n"
    )


def _transform_comment_noise(src: str) -> str:
    return "# metamorphic benign comment\n" + src.rstrip() + "\n# end\n"


def _transform_multiline_call(src: str) -> str:
    return re.sub(
        r"cur\.execute\(([^,\n]+),\s*\(([^)\n]+)\)\)",
        r"cur.execute(\n        \1,\n        (\2),\n    )",
        src,
    )


def _transform_jsx_comment(src: str) -> str:
    return (
        "// metamorphic jsx comment\n"
        + src.replace("return <", "return (\n    <")
        .replace(" />;", " />\n  );")
        .replace("</a>;", "</a>\n  );")
    )


def _transform_multiline_jsx(src: str) -> str:
    return src.replace(" target=", "\n      target=").replace(
        " dangerouslySetInnerHTML=", "\n      dangerouslySetInnerHTML="
    )


def _transform_tsx_rename(src: str) -> str:
    out = re.sub(r"\bBio\b", "ProfileCard", src)
    out = re.sub(r"\bExtLink\b", "ExternalAnchor", out)
    out = re.sub(r"\bhref\b", "targetUrl", out)
    return out


def _transform_ts_comment(src: str) -> str:
    return "// metamorphic ts comment\n" + src


def _transform_ts_multiline(src: str) -> str:
    return src.replace(" = ", " =\n  ")


def _transform_ts_alias(src: str) -> str:
    return "const _metaMarker = 1;\n" + src


def _transform_go_comment(src: str) -> str:
    return "// metamorphic go comment\n" + src


def _transform_go_multiline(src: str) -> str:
    return src.replace("\tresp, err :=", "\n\tresp, err :=").replace("\treturn ", "\n\treturn ")


def _run_metamorphic_case(
    *,
    gate: str,
    filename: str,
    src: str,
    check_ast: bool = False,
) -> list[str]:
    if check_ast:
        ast.parse(src)
    with tempfile.TemporaryDirectory(prefix="dev_skills_meta_") as tmp:
        (Path(tmp) / filename).write_text(src, encoding="utf-8")
        return _run_gate_for_dir(gate, Path(tmp))


def run_bidirectional_metamorphic() -> dict[str, Any]:
    py_sec_pos = [
        (
            "meta-pos-sqli",
            "SEC_APP_INJECTION_SQL_OR_CMD",
            "def run_q(cur, raw_val: str):\n"
            '    query_str = f"SELECT * FROM items WHERE name = \'{raw_val}\'"\n'
            "    return cur.execute(query_str)\n",
        ),
        (
            "meta-pos-pickle",
            "SEC_APP_UNSAFE_DESER_OR_EVAL",
            "import pickle\n"
            "def load_item(cur, raw_val: bytes):\n"
            "    return pickle.loads(raw_val)\n",
        ),
    ]
    py_sec_neg = [
        (
            "meta-neg-sqli-param",
            "def run_q(cur, raw_val: str):\n"
            '    query_str = "SELECT * FROM items WHERE name = %s"\n'
            "    return cur.execute(query_str, (raw_val,))\n",
        ),
        (
            "meta-neg-json",
            "import json\ndef load_item(cur, raw_val: str):\n    return json.loads(raw_val)\n",
        ),
    ]
    py_sec_transforms = (
        ("rename", lambda s: _transform_rename(s, "v2")),
        ("dead_branch", _transform_dead_branch_wrap),
        ("extract_helper", lambda s: _transform_extract_helper(s, "_inner_exec")),
        ("comment_noise", _transform_comment_noise),
        ("multiline_call", _transform_multiline_call),
    )

    suites: list[dict[str, Any]] = [
        {
            "gate": "sec",
            "filename": "sample.py",
            "check_ast": True,
            "positives": py_sec_pos,
            "negatives": py_sec_neg,
            "transforms": py_sec_transforms,
        },
        {
            "gate": "be",
            "filename": "sample.py",
            "check_ast": True,
            "positives": [
                (
                    "meta-pos-be-n1",
                    "BE_N_PLUS_ONE_LOOP_IO",
                    "import requests\n"
                    "def load_users(ids: list[int]) -> list:\n"
                    "    rows = []\n"
                    "    for raw_val in ids:\n"
                    '        url = f"https://api.example.com/u/{raw_val}"\n'
                    "        resp = requests.get(url, timeout=5)\n"
                    "        rows.append(resp.json())\n"
                    "    return rows\n",
                ),
                (
                    "meta-pos-be-silent-except",
                    "BE_BARE_OR_SILENT_EXCEPT",
                    "def parse_payload(raw_val: str) -> dict:\n"
                    "    try:\n"
                    '        return {"v": int(raw_val)}\n'
                    "    except Exception:\n"
                    "        pass\n"
                    "    return {}\n",
                ),
            ],
            "negatives": [
                (
                    "meta-neg-be-batch",
                    "import requests\n"
                    "def load_users(ids: list[int]) -> dict:\n"
                    '    url = "https://api.example.com/u/batch"\n'
                    '    resp = requests.post(url, json={"ids": ids}, timeout=5)\n'
                    "    return resp.json()\n",
                ),
                (
                    "meta-neg-be-handled-except",
                    "import logging\n"
                    "logger = logging.getLogger(__name__)\n"
                    "def parse_payload(raw_val: str) -> dict:\n"
                    "    try:\n"
                    '        return {"v": int(raw_val)}\n'
                    "    except ValueError as exc:\n"
                    '        logger.warning("invalid payload: %s", exc)\n'
                    "        return {}\n",
                ),
            ],
            "transforms": (
                ("rename", lambda s: _transform_rename(s, "v2")),
                ("comment_noise", _transform_comment_noise),
                ("multiline_call", _transform_multiline_call),
            ),
        },
        {
            "gate": "ui",
            "filename": "sample.tsx",
            "check_ast": False,
            "positives": [
                (
                    "meta-pos-ui-html-sink",
                    "UI_DANGEROUS_HTML_SINK",
                    "export function Bio({ html }: { html: string }) {\n"
                    "  return <div dangerouslySetInnerHTML={{ __html: html }} />;\n"
                    "}\n",
                ),
                (
                    "meta-pos-ui-target-blank",
                    "UI_UNSAFE_TARGET_BLANK",
                    "export function ExtLink({ href }: { href: string }) {\n"
                    '  return <a href={href} target="_blank">Open</a>;\n'
                    "}\n",
                ),
            ],
            "negatives": [
                (
                    "meta-neg-ui-text",
                    "export function Bio({ text }: { text: string }) {\n"
                    "  return <div>{text}</div>;\n"
                    "}\n",
                ),
                (
                    "meta-neg-ui-target-safe",
                    "export function ExtLink({ href }: { href: string }) {\n"
                    '  return <a href={href} target="_blank" rel="noopener noreferrer">Open</a>;\n'
                    "}\n",
                ),
            ],
            "transforms": (
                ("jsx_comment", _transform_jsx_comment),
                ("multiline_jsx", _transform_multiline_jsx),
                ("tsx_rename", _transform_tsx_rename),
            ),
        },
        {
            "gate": "sec",
            "filename": "sample.ts",
            "check_ast": False,
            "positives": [
                (
                    "meta-pos-ts-secret",
                    "SEC_SECRET_LITERAL",
                    'export const apiToken = "'
                    + "ghp_"
                    + ("1234567890abcdef" * 2)
                    + '1234";\n',
                ),
            ],
            "negatives": [
                (
                    "meta-neg-ts-env",
                    'export const apiToken = process.env.API_TOKEN ?? "";\n',
                ),
            ],
            "transforms": (
                ("ts_comment", _transform_ts_comment),
                ("ts_multiline", _transform_ts_multiline),
                ("ts_alias", _transform_ts_alias),
            ),
        },
        {
            "gate": "be",
            "filename": "sample.go",
            "check_ast": False,
            "positives": [
                (
                    "meta-pos-go-unclosed",
                    "BE_UNCLOSED_RESOURCE_OR_LEAK",
                    "package main\n"
                    'import "net/http"\n'
                    "func fetchStatus(url string) (int, error) {\n"
                    "\tresp, err := http.Get(url)\n"
                    "\tif err != nil {\n"
                    "\t\treturn 0, err\n"
                    "\t}\n"
                    "\treturn resp.StatusCode, nil\n"
                    "}\n",
                ),
            ],
            "negatives": [
                (
                    "meta-neg-go-tag-get",
                    "package main\n"
                    'import "reflect"\n'
                    "func readTag(sf reflect.StructField) string {\n"
                    '\treturn sf.Tag.Get("json")\n'
                    "}\n",
                ),
            ],
            "transforms": (
                ("go_comment", _transform_go_comment),
                ("go_multiline", _transform_go_multiline),
            ),
        },
    ]

    pos_failures: list[dict[str, Any]] = []
    neg_failures: list[dict[str, Any]] = []
    pos_checks = 0
    neg_checks = 0

    for suite in suites:
        gate = suite["gate"]
        filename = suite["filename"]
        check_ast = bool(suite["check_ast"])
        transforms = suite["transforms"]

        for cid, expected_rule, base_src in suite["positives"]:
            for tname, tfn in transforms:
                pos_checks += 1
                mutated = tfn(base_src)
                try:
                    got = set(
                        _run_metamorphic_case(
                            gate=gate,
                            filename=filename,
                            src=mutated,
                            check_ast=check_ast,
                        )
                    )
                except SyntaxError as exc:
                    pos_failures.append({"case_id": cid, "transform": tname, "error": str(exc)})
                    continue
                if expected_rule not in got:
                    pos_failures.append(
                        {
                            "case_id": cid,
                            "transform": tname,
                            "expected": expected_rule,
                            "got": sorted(got),
                        }
                    )

        for cid, base_src in suite["negatives"]:
            for tname, tfn in transforms:
                neg_checks += 1
                mutated = tfn(base_src)
                try:
                    got_list = _run_metamorphic_case(
                        gate=gate,
                        filename=filename,
                        src=mutated,
                        check_ast=check_ast,
                    )
                except SyntaxError as exc:
                    neg_failures.append({"case_id": cid, "transform": tname, "error": str(exc)})
                    continue
                if got_list:
                    neg_failures.append(
                        {"case_id": cid, "transform": tname, "unexpected_fp": got_list}
                    )

    return {
        "pos_checks": pos_checks,
        "pos_failures": pos_failures,
        "neg_checks": neg_checks,
        "neg_failures": neg_failures,
        "passed": not pos_failures and not neg_failures,
    }


def check_demote_guardrail(
    demoted_rules: set[str],
    cve_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rep = cve_report or run_cve_eval()
    blocked: list[dict[str, Any]] = []
    for item in rep.get("results") or []:
        expected = set(item.get("expected_rule_ids") or [])
        if expected & demoted_rules:
            blocked.append(
                {
                    "cve_id": item["cve_id"],
                    "affected_rules": sorted(expected & demoted_rules),
                }
            )
    return {
        "allowed": len(blocked) == 0,
        "blocked_by": blocked,
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((pct / 100.0) * len(ordered))) - 1))
    return round(ordered[idx], 2)


def _evaluate_single_external_repo(
    entry: dict[str, Any],
    *,
    git_bin: str,
    timed_runs: int,
    clone_timeout_sec: int,
) -> dict[str, Any]:
    repo_spec = str(entry.get("repo") or "")
    commit = str(entry.get("commit") or "")
    if commit != "HEAD" and not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit):
        return {
            "repo": repo_spec,
            "commit": commit,
            "status": "PIN_ERROR",
            "detail": f"unpinned commit '{commit}' (expected 7-40 hex SHA)",
        }
    url = (
        repo_spec
        if repo_spec.startswith(("http://", "https://", "file://", "/", "\\"))
        or (len(repo_spec) > 1 and repo_spec[1] == ":")
        else f"https://github.com/{repo_spec}.git"
    )
    with tempfile.TemporaryDirectory(prefix="dev_skills_ext_repo_") as tmp:
        clone_dir = Path(tmp) / "repo"
        proc: subprocess.CompletedProcess[str] | None = None
        last_exc: Exception | None = None
        for attempt in range(2):
            if clone_dir.exists():
                shutil.rmtree(clone_dir, ignore_errors=True)
            try:
                proc = subprocess.run(
                    [git_bin, "clone", "--depth", "1", url, str(clone_dir)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=clone_timeout_sec,
                    check=False,
                )
                last_exc = None
                if proc.returncode == 0:
                    break
            except (OSError, subprocess.SubprocessError) as exc:
                last_exc = exc
            if attempt == 0:
                time.sleep(2.0)
        if last_exc is not None:
            return {"repo": repo_spec, "status": "CLONE_ERROR", "detail": str(last_exc)}
        if proc is None or proc.returncode != 0:
            err_msg = (
                (proc.stderr or proc.stdout or f"exit={proc.returncode}")
                if proc is not None
                else "clone failed"
            )
            return {
                "repo": repo_spec,
                "status": "CLONE_ERROR",
                "detail": err_msg[:200],
            }
        if re.fullmatch(r"[0-9a-fA-F]{7,40}", commit):
            subprocess.run(
                [git_bin, "-C", str(clone_dir), "fetch", "--depth", "1", "origin", commit],
                capture_output=True,
                timeout=clone_timeout_sec,
                check=False,
            )
            subprocess.run(
                [git_bin, "-C", str(clone_dir), "checkout", "--force", commit],
                capture_output=True,
                timeout=clone_timeout_sec,
                check=False,
            )

        t0 = time.perf_counter()
        last_rep = deliver_gate.run_deliver_gate(
            clone_dir,
            lang="en",
            strict_unknown=False,
            no_suppress=True,
            with_ci_lint=False,
        )
        p50 = round((time.perf_counter() - t0) * 1000.0, 2)
        if timed_runs > 1:
            t1 = time.perf_counter()
            last_rep = deliver_gate.run_deliver_gate(
                clone_dir,
                lang="en",
                strict_unknown=False,
                no_suppress=True,
                with_ci_lint=False,
            )
            p50 = round(statistics.median([p50, (time.perf_counter() - t1) * 1000.0]), 2)
        scanned = int(
            last_rep.get("scanned_files") or last_rep.get("total_scanned_files") or 0
        )
        f_cnt = len(last_rep.get("findings") or [])
        return {
            "repo": repo_spec,
            "commit": commit,
            "status": "OK",
            "scanned_files": scanned,
            "findings": f_cnt,
            "findings_per_file": round(f_cnt / max(scanned, 1), 4),
            "p50_ms": p50,
            "gate_timings_ms": last_rep.get("gate_timings_ms", {}),
        }


def run_external_corpus_eval(
    manifest_path: Path | None = None,
    *,
    max_repos: int | None = None,
    timed_runs: int = 1,
    clone_timeout_sec: int = 60,
    repo_urls: list[str] | None = None,
) -> dict[str, Any]:
    path = manifest_path or DEFAULT_MANIFEST_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = list(data.get("external_repos") or [])
    if repo_urls is not None:
        targets = [{"repo": u, "commit": "HEAD"} for u in repo_urls]
    else:
        targets = entries[:max_repos] if max_repos is not None else entries

    git_bin = shutil.which("git")
    if not git_bin:
        return {"error": "git not found", "repos": [], "p50_ms": 0.0, "p95_ms": 0.0}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(2, len(targets)))) as pool:
        results = list(
            pool.map(
                lambda entry: _evaluate_single_external_repo(
                    entry,
                    git_bin=git_bin,
                    timed_runs=timed_runs,
                    clone_timeout_sec=clone_timeout_sec,
                ),
                targets,
            )
        )

    latencies_ms = [float(r["p50_ms"]) for r in results if r.get("status") == "OK"]
    total_files = sum(int(r.get("scanned_files") or 0) for r in results if r.get("status") == "OK")
    total_findings = sum(int(r.get("findings") or 0) for r in results if r.get("status") == "OK")

    return {
        "repo_count": len(results),
        "ok_count": sum(1 for r in results if r.get("status") == "OK"),
        "total_scanned_files": total_files,
        "total_findings": total_findings,
        "overall_findings_per_file": round(total_findings / max(total_files, 1), 4),
        "p50_ms": _percentile(latencies_ms, 50.0),
        "p95_ms": _percentile(latencies_ms, 95.0),
        "repos": results,
    }


def run_ground_truth_eval(manifest_path: Path | None = None) -> dict[str, Any]:
    path = manifest_path or DEFAULT_MANIFEST_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = list(data.get("ground_truth_cases") or [])
    tp = fp = fn = tn = 0
    details: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="dev_skills_gt_") as tmp:
        root = Path(tmp)
        for item in cases:
            cid = str(item["case_id"])
            cdir = root / cid
            files_map = dict(item.get("files") or {})
            if files_map:
                for rel, src in files_map.items():
                    fp_path = cdir / str(rel)
                    fp_path.parent.mkdir(parents=True, exist_ok=True)
                    fp_path.write_text(str(src), encoding="utf-8")
            else:
                fp_path = cdir / str(item["rel_path"])
                fp_path.parent.mkdir(parents=True, exist_ok=True)
                fp_path.write_text(str(item["content"]), encoding="utf-8")
            got = set(_run_gate_for_dir(str(item["gate"]), cdir))
            expected_tp = bool(item.get("expected_tp"))
            expected_rules = set(item.get("expected_rule_ids") or [])
            if expected_tp:
                if expected_rules.issubset(got) and bool(expected_rules):
                    tp += 1
                    extra = got - expected_rules
                    if extra:
                        fp += len(extra)
                        details.append(
                            {"case_id": cid, "outcome": "EXTRA_FP", "extra": sorted(extra)}
                        )
                else:
                    fn += 1
                    details.append({"case_id": cid, "outcome": "FN", "got": sorted(got)})
            else:
                if got:
                    fp += 1
                    details.append({"case_id": cid, "outcome": "FP", "got": sorted(got)})
                else:
                    tn += 1
    precision = round(tp / max(tp + fp, 1), 4)
    recall = round(tp / max(tp + fn, 1), 4)
    f1 = round((2 * precision * recall) / max(precision + recall, 1e-9), 4)
    return {
        "total": len(cases),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "precision_ci_95": [
            round(clopper_pearson_lower_95(tp + fp, tp), 4),
            round(clopper_pearson_upper_95(tp + fp, tp), 4),
        ],
        "recall_ci_95": [
            round(clopper_pearson_lower_95(tp + fn, tp), 4),
            round(clopper_pearson_upper_95(tp + fn, tp), 4),
        ],
        "passes_precision_floor": precision >= 0.90 and fn == 0,
        "mismatches": details,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Corpus, CVE, and metamorphic gate evaluator.")
    parser.add_argument(
        "--mode",
        choices=("all", "negatives", "cve", "metamorphic", "external", "ground-truth"),
        default="all",
    )
    parser.add_argument("--neg-count", type=int, default=600)
    parser.add_argument("--max-repos", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    out: dict[str, Any] = {}
    ok = True
    if args.mode in {"all", "negatives"}:
        neg_rep = run_wild_negative_eval(count=args.neg_count)
        out["wild_negatives"] = neg_rep
        if not neg_rep["passes_half_percent_bound"]:
            ok = False
    if args.mode in {"all", "cve"}:
        cve_rep = run_cve_eval()
        out["cve_eval"] = cve_rep
        if cve_rep["fn"] > 0 or cve_rep["fixed_fp"] > 0:
            ok = False
    if args.mode in {"all", "metamorphic"}:
        meta_rep = run_bidirectional_metamorphic()
        out["metamorphic"] = meta_rep
        if not meta_rep["passed"]:
            ok = False
    if args.mode in {"all", "ground-truth"}:
        gt_rep = run_ground_truth_eval()
        out["ground_truth"] = gt_rep
        if not gt_rep["passes_precision_floor"]:
            ok = False
    if args.mode == "external":
        ext_rep = run_external_corpus_eval(max_repos=args.max_repos)
        out["external"] = ext_rep
        if ext_rep.get("ok_count", 0) == 0:
            ok = False

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        if "wild_negatives" in out:
            wn = out["wild_negatives"]
            print(
                f"[NEG] n={wn['n']} fp={wn['fp']} upper_95={wn['fp_upper_95']:.4%} "
                f"target<0.5%={wn['passes_half_percent_bound']} ({wn['elapsed_ms']}ms)"
            )
        if "cve_eval" in out:
            ce = out["cve_eval"]
            print(
                f"[CVE] total={ce['total']} tp={ce['tp']} fn={ce['fn']} "
                f"fixed_fp={ce['fixed_fp']} splits={ce['splits']}"
            )
        if "metamorphic" in out:
            me = out["metamorphic"]
            print(
                f"[META] pos={me['pos_checks']} (fail={len(me['pos_failures'])}) "
                f"neg={me['neg_checks']} (fail={len(me['neg_failures'])})"
            )
        if "ground_truth" in out:
            gt = out["ground_truth"]
            print(
                f"[GT] total={gt['total']} tp={gt['tp']} fp={gt['fp']} fn={gt['fn']} "
                f"precision={gt['precision']:.2%} recall={gt['recall']:.2%}"
            )
        if "external" in out:
            ex = out["external"]
            print(
                f"[EXT] repos={ex['ok_count']}/{ex['repo_count']} "
                f"files={ex['total_scanned_files']} findings={ex['total_findings']} "
                f"p50={ex['p50_ms']}ms p95={ex['p95_ms']}ms"
            )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
