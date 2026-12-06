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
    expected_rules: tuple[str, ...] = ()
    expected_count: int | None = None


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
        BenchCase("go-sec-sqli-bad", "go", "sec", True, {
            "repo.go": (
                'package main\nimport "database/sql"\n'
                'func q(db *sql.DB, id string) { db.Query("SELECT * FROM u WHERE id=" + id) }\n'
            ),
        }),
        BenchCase("go-polyglot-delete-ok", "go", "be", False, {
            "web/client.ts": (
                "export function deleteItem(id: string) {\n"
                "    return fetch('/api/' + id, { signal: AbortSignal.timeout(5000) });\n"
                "}\n"
            ),
            "api/store.go": (
                "package api\n"
                "func dropKeys(m map[string]int, keys []string) {\n"
                "    for _, k := range keys { delete(m, k) }\n"
                "}\n"
            ),
        }),
        BenchCase("rs-sec-cmd-bad", "rust", "sec", True, {
            "cmd.rs": (
                "use std::process::Command;\n"
                'pub fn run(a: &str) { let _ = Command::new("sh").arg("-c").arg(a).output(); }\n'
            ),
        }),
        BenchCase("java-be-empty-catch-bad", "java", "be", True, {
            "Svc.java": (
                "public class Svc {\n"
                "    public void run() { try { work(); } catch (Exception e) {} }\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-clean-ok", "java", "be", False, {
            "Svc.java": (
                "public class Svc {\n"
                "    public int add(int a, int b) { return a + b; }\n"
                "}\n"
            ),
        }),
        BenchCase("ts-be-clean-ok", "typescript", "be", False, {
            "math.ts": "export function add(a: number, b: number): number { return a + b; }\n",
        }),
        BenchCase("rs-be-async-blocking-bad", "rust", "be", True, {
            "worker.rs": (
                "pub async fn pause() {\n"
                "    std::thread::sleep(std::time::Duration::from_secs(1));\n"
                "}\n"
            ),
        }),
        BenchCase("rs-be-lock-await-bad", "rust", "be", True, {
            "state.rs": (
                "pub async fn update(m: &std::sync::Mutex<i32>) {\n"
                "    let g = m.lock();\n"
                "    do_io().await;\n"
                "    drop(g);\n"
                "}\n"
            ),
        }),
        BenchCase("rs-be-lock-drop-ok", "rust", "be", False, {
            "state.rs": (
                "pub async fn update(m: &std::sync::Mutex<i32>) {\n"
                "    let g = m.lock();\n"
                "    drop(g);\n"
                "    do_io().await;\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-unclosed-stream-bad", "java", "be", True, {
            "Reader.java": (
                "import java.io.*;\npublic class Reader {\n"
                "    public int readOne(String p) throws Exception {\n"
                "        FileInputStream fis = new FileInputStream(p);\n"
                "        return fis.read();\n"
                "    }\n}\n"
            ),
        }),
        BenchCase("java-be-try-with-resources-ok", "java", "be", False, {
            "Reader.java": (
                "import java.io.*;\npublic class Reader {\n"
                "    public int readOne(String p) throws Exception {\n"
                "        try (FileInputStream fis = new FileInputStream(p)) {\n"
                "            return fis.read();\n"
                "        }\n    }\n}\n"
            ),
        }),
        BenchCase("java-sec-jackson-deser-bad", "java", "sec", True, {
            "Cfg.java": (
                "public class Cfg {\n"
                "    public void init(ObjectMapper m) { m.enableDefaultTyping(); }\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-client-no-timeout-bad", "go", "be", True, {
            "client.go": (
                'package main\nimport "net/http"\n'
                "func mk() *http.Client { return &http.Client{} }\n"
            ),
        }),
        BenchCase("go-be-client-timeout-ok", "go", "be", False, {
            "client.go": (
                'package main\nimport ("net/http"; "time")\n'
                "func mk() *http.Client { return &http.Client{Timeout: 5 * time.Second} }\n"
            ),
        }),
        BenchCase("go-be-ctx-bg-handler-bad", "go", "be", True, {
            "srv.go": (
                'package main\nimport ("context"; "net/http")\n'
                "func h(w http.ResponseWriter, r *http.Request) {\n"
                '    db.QueryContext(context.Background(), "SELECT 1")\n'
                "}\n"
            ),
        }),
        BenchCase("java-sec-polyglot-bola-bypass-bad", "java", "sec", True, {
            "web/auth.ts": (
                "export function authorize(actor_id: string) {\n"
                '  if (!actor_id) { throw new Error("403 Forbidden"); }\n'
                "}\n"
            ),
            "OrderController.java": (
                "public class OrderController {\n"
                '    @GetMapping("/orders/{id}")\n'
                "    public String get(String id) { authorize(id); return id; }\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-multiline-try-with-resources-ok", "java", "be", False, {
            "Reader.java": (
                "import java.io.*;\npublic class Reader {\n"
                "    public int readOne(String p) throws Exception {\n"
                "        try (\n"
                "            FileInputStream fis =\n"
                "                new FileInputStream(p)) {\n"
                "            return fis.read();\n"
                "        }\n    }\n}\n"
            ),
        }),
        BenchCase("java-be-autocloseable-field-ok", "java", "be", False, {
            "Store.java": (
                "import java.io.*;\npublic class Store implements AutoCloseable {\n"
                "    private FileInputStream fis;\n"
                "    public void open(String p) throws Exception {\n"
                "        fis = new FileInputStream(p);\n"
                "    }\n"
                "    public void close() throws IOException { fis.close(); }\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-nested-client-timeout-ok", "go", "be", False, {
            "client.go": (
                'package main\nimport ("net/http"; "time")\n'
                "var c = &http.Client{Transport: &http.Transport{MaxIdleConns: 10}, "
                "Timeout: 5 * time.Second}\n"
            ),
        }),
        BenchCase("go-be-wrapper-returns-resp-ok", "go", "be", False, {
            "fetch.go": (
                'package main\nimport "net/http"\n'
                "func fetch(c *http.Client, req *http.Request) (*http.Response, error) {\n"
                "    resp, err := c.Do(req)\n"
                "    if err != nil { return nil, err }\n"
                "    return resp, nil\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-alias-body-close-ok", "go", "be", False, {
            "alias.go": (
                'package main\nimport "net/http"\n'
                "func call(c *http.Client, req *http.Request) {\n"
                "    resp, err := c.Do(req)\n"
                "    if err != nil { return }\n"
                "    r := resp\n"
                "    defer r.Body.Close()\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-long-fn-body-close-ok", "go", "be", False, {
            "long.go": (
                'package main\nimport "net/http"\n'
                "func call(c *http.Client, req *http.Request) {\n"
                "    resp, err := c.Do(req)\n"
                "    if err != nil { return }\n"
                + ("    _ = 1\n" * 120)
                + "    defer resp.Body.Close()\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-assign-do-missing-close-bad", "go", "be", True, {
            "leak.go": (
                'package main\nimport "net/http"\n'
                "func call(c *http.Client, req *http.Request) {\n"
                "    var resp *http.Response\n"
                "    var err error\n"
                "    resp, err = c.Do(req)\n"
                "    _ = err\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-client-zero-timeout-bad", "go", "be", True, {
            "zero.go": (
                'package main\nimport "net/http"\n'
                "var c = &http.Client{Timeout: 0}\n"
            ),
        }),
        BenchCase("rs-be-tokio-import-std-mutex-bad", "rust", "be", True, {
            "state.rs": (
                "use tokio::sync::mpsc;\n"
                "pub async fn update(m: &std::sync::Mutex<i32>) {\n"
                "    let g = m.lock();\n"
                "    do_io().await;\n"
                "}\n"
            ),
        }),
        BenchCase("rs-be-unrelated-spawn-blocking-bad", "rust", "be", True, {
            "worker.rs": (
                "pub async fn f() {\n"
                "    tokio::task::spawn_blocking(|| {});\n"
                '    std::fs::read("x");\n'
                "}\n"
            ),
        }),
        BenchCase("java-sec-jaxrs-client-interface-ok", "java", "sec", False, {
            "UserClient.java": (
                "@RegisterRestClient\n"
                "public interface UserClient {\n"
                '    @Path("/users/{id}")\n'
                "    String get(String id);\n"
                "}\n"
            ),
        }),
        BenchCase("java-sec-jaxrs-server-interface-bad", "java", "sec", True, {
            "UserApi.java": (
                '@Path("/users/{id}")\n'
                "public interface UserApi {\n"
                "    @GET String get(String id);\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-multi-resource-try-ok", "java", "be", False, {
            "Reader.java": (
                "import java.io.*;\npublic class Reader {\n"
                "    public int readOne(String p) throws Exception {\n"
                "        try (FileInputStream fis = new FileInputStream(p);\n"
                "             BufferedReader br = new BufferedReader("
                "new InputStreamReader(fis))) {\n"
                "            return br.read();\n"
                "        }\n    }\n}\n"
            ),
        }),
        BenchCase("java-be-partial-close-leak-bad", "java", "be", True, {
            "Copier.java": (
                "import java.io.*;\npublic class Copier {\n"
                "    public void copy(String a, String b) throws Exception {\n"
                "        FileInputStream in = new FileInputStream(a);\n"
                "        FileOutputStream out = new FileOutputStream(b);\n"
                "        out.close();\n"
                "    }\n}\n"
            ),
        }),
        BenchCase("java-be-cross-class-autocloseable-bad", "java", "be", True, {
            "Mixed.java": (
                "import java.io.*;\n"
                "class Store implements AutoCloseable {\n"
                "    private FileInputStream fis;\n"
                "    public void open(String p) throws Exception { "
                "fis = new FileInputStream(p); }\n"
                "    public void close() throws IOException { fis.close(); }\n"
                "}\n"
                "class Reader {\n"
                "    public int readOne(String p) throws Exception {\n"
                "        FileInputStream fis = new FileInputStream(p);\n"
                "        return fis.read();\n"
                "    }\n}\n"
            ),
        }),
        BenchCase("go-be-factory-return-type-ok", "go", "be", False, {
            "client.go": (
                'package main\nimport ("net/http"; "time")\n'
                "var dc = &http.Client{Timeout: 5 * time.Second}\n"
                "func NewClient() *http.Client { return dc }\n"
            ),
        }),
        BenchCase("go-be-zero-mul-timeout-bad", "go", "be", True, {
            "client.go": (
                'package main\nimport ("net/http"; "time")\n'
                "var c = &http.Client{Timeout: 0 * time.Second}\n"
            ),
        }),
        BenchCase("rs-be-mixed-tokio-std-mutex-ok", "rust", "be", False, {
            "state.rs": (
                "use std::sync::Mutex as StdMutex;\n"
                "use tokio::sync::Mutex;\n"
                "pub async fn f(m: &Mutex<i32>, s: &StdMutex<i32>) {\n"
                "    let g = m.lock().await;\n"
                "    drop(g);\n"
                "    if let Ok(h) = s.lock() {\n"
                "        drop(h);\n"
                "    }\n"
                "    do_io().await;\n"
                "}\n"
            ),
        }),
        BenchCase("rs-be-bare-spawn-blocking-ok", "rust", "be", False, {
            "worker.rs": (
                "pub async fn f() {\n"
                '    tokio::task::spawn_blocking(move || std::fs::read("x"));\n'
                "}\n"
            ),
        }),
        BenchCase("rs-be-bare-spawn-blocking-leak-bad", "rust", "be", True, {
            "worker.rs": (
                "pub async fn f(cond: bool) {\n"
                "    tokio::task::spawn_blocking(move || do_a());\n"
                '    if cond { std::fs::read("x"); }\n'
                "}\n"
            ),
        }),
        BenchCase("go-sec-polyglot-authorize-bypass-bad", "go", "sec", True, {
            "web/auth.ts": (
                "export function authorize(id: string) { if (!id) throw new Error('403'); }\n"
            ),
            "routes.go": (
                "package main\nfunc s(r *Router) {\n"
                '    r.GET("/orders/:id", func(c *Context) { authorize(c.Param("id")) })\n'
                "}\n"
            ),
        }),
        BenchCase("rs-sec-polyglot-authorize-bypass-bad", "rust", "sec", True, {
            "web/auth.ts": (
                "export function authorize(id: string) { if (!id) throw new Error('403'); }\n"
            ),
            "routes.rs": (
                '#[get("/orders/{id}")]\n'
                "pub async fn get_order(id: String) { authorize(&id); }\n"
            ),
        }),
        BenchCase("java-sec-jaxrs-client-import-server-bad", "java", "sec", True, {
            "OrderResource.java": (
                "import javax.ws.rs.client.ClientBuilder;\n"
                "@Path(\"/orders\")\n"
                "public class OrderResource {\n"
                "    @GET @Path(\"/orders/{id}\")\n"
                "    public String get(String id) { return \"order\"; }\n"
                "}\n"
            ),
        }),
        BenchCase("go-sec-bola-shadowed-authorize-bad", "go", "sec", True, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func authorize(w http.ResponseWriter, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"no\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "routes.go": (
                "package main\n"
                "import \"net/http\"\n"
                "func authorize(r *http.Request) { _ = r }\n"
                "func register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) { authorize(r) })\n"
                "    })\n"
                "}\n"
            ),
        }),
        BenchCase("go-sec-bola-log-string-bad", "go", "sec", True, {
            "routes.go": (
                "package main\n"
                "import (\"log\"; \"net/http\")\n"
                "func register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) {\n"
                "        id := r.PathValue(\"id\")\n"
                "        log.Printf(\"owner_id=%s\", id)\n"
                "        w.Write([]byte(id))\n"
                "    })\n"
                "}\n"
            ),
        }),
        BenchCase("java-sec-bola-403-string-bad", "java", "sec", True, {
            "OrderController.java": (
                "public class OrderController {\n"
                "    @GetMapping(\"/orders/{id}\")\n"
                "    public String get(String id) { return \"403 Forbidden\"; }\n"
                "}\n"
            ),
        }),
        BenchCase("go-sec-bola-cross-pkg-helper-ok", "go", "sec", False, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func CheckOwner(w http.ResponseWriter, r *http.Request, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"forbidden\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "routes.go": (
                "package main\n"
                "import (\"net/http\"; \"app/auth\")\n"
                "func register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) {\n"
                "        if !auth.CheckOwner(w, r, r.PathValue(\"id\")) { return }\n"
                "    })\n"
                "}\n"
            ),
        }),
        BenchCase("rs-sec-bola-cross-mod-helper-ok", "rust", "sec", False, {
            "auth/authz.rs": (
                "pub fn check_owner(actor_id: &str) -> Result<(), &'static str> {\n"
                "    if actor_id.is_empty() { return Err(\"StatusCode::FORBIDDEN\"); }\n"
                "    Ok(())\n"
                "}\n"
            ),
            "routes.rs": (
                "#[get(\"/orders/{id}\")]\n"
                "pub async fn get_order(id: String) { let _ = auth::check_owner(&id); }\n"
            ),
        }),
        BenchCase("java-be-field-close-quietly-ok", "java", "be", False, {
            "Store.java": (
                "import java.io.*;\n"
                "public class Store {\n"
                "    private FileInputStream fis;\n"
                "    public Store(String p) throws IOException {\n"
                "        this.fis = new FileInputStream(p);\n"
                "    }\n"
                "    public void shutdown() { IOUtils.closeQuietly(fis); }\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-package-private-field-ok", "java", "be", False, {
            "Store.java": (
                "import java.io.*;\n"
                "public class Store {\n"
                "    FileInputStream fis;\n"
                "    Store(String p) throws IOException { this.fis = new FileInputStream(p); }\n"
                "    void shutdown() throws IOException { fis.close(); }\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-const-timeout-ok", "go", "be", False, {
            "client.go": (
                "package main\n"
                "import (\"net/http\"; \"time\")\n"
                "const defaultTimeout = 5 * time.Second\n"
                "func newClient() *http.Client {\n"
                "    c := &http.Client{}\n"
                "    c.Timeout = defaultTimeout\n"
                "    return c\n"
                "}\n"
            ),
        }),
        BenchCase("rs-be-lock-tokio-spawn-async-ok", "rust", "be", False, {
            "worker.rs": (
                "use std::sync::Mutex;\n"
                "pub async fn run(m: &Mutex<i32>) {\n"
                "    let g = match m.lock() { Ok(g) => g, Err(_) => return };\n"
                "    tokio::spawn(async move { do_work().await; });\n"
                "    drop(g);\n"
                "}\n"
            ),
        }),
        BenchCase("java-sec-jaxrs-v1-string-brace-client-ok", "java", "sec", False, {
            "UserClient.java": (
                "@RegisterRestClient(configKey = \"users\")\n"
                "@Produces(\"application/json\")\n"
                "@Consumes(\"application/json\")\n"
                "@Path(\"/users/{id}\")\n"
                "public interface UserClient {\n"
                "    default String fmt() { return \"/{ \"; }\n"
                "    @GET String get(String id);\n"
                "}\n"
            ),
        }),
        BenchCase("java-sec-jaxrs-v1-string-brace-server-bad", "java", "sec", True, {
            "MixedApi.java": (
                "@RegisterRestClient\n"
                "@Path(\"/clients/{id}\")\n"
                "public interface UserClient {\n"
                "    default String fmt() { return \"/{ \"; }\n"
                "}\n"
                "public class OrderResource {\n"
                "    @GET @Path(\"/orders/{id}\")\n"
                "    public String get(String id) { return \"/{ \"; }\n"
                "}\n"
            ),
        }, expected_rules=("SEC_APP_BOLA_MISSING_AUTHZ",), expected_count=1),
        BenchCase("go-sec-bola-closure-shadow-n3-bad", "go", "sec", True, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func authorize(w http.ResponseWriter, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"no\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "routes.go": (
                "package main\n"
                "import \"net/http\"\n"
                "func register() {\n"
                "    authorize := func(r *http.Request) { _ = r }\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) { authorize(r) })\n"
                "}\n"
            ),
        }, expected_rules=("SEC_APP_BOLA_MISSING_AUTHZ",), expected_count=1),
        BenchCase("rs-sec-bola-closure-shadow-n3-bad", "rust", "sec", True, {
            "auth/authz.rs": (
                "pub fn check_owner(actor_id: &str) -> Result<(), &'static str> {\n"
                "    if actor_id.is_empty() { return Err(\"StatusCode::FORBIDDEN\"); }\n"
                "    Ok(())\n"
                "}\n"
            ),
            "routes.rs": (
                "#[get(\"/orders/{id}\")]\n"
                "pub async fn get_order(id: String) {\n"
                "    let check_owner = |s: &str| { let _ = s; };\n"
                "    check_owner(&id);\n"
                "}\n"
            ),
        }, expected_rules=("SEC_APP_BOLA_MISSING_AUTHZ",), expected_count=1),
        BenchCase("go-sec-bola-same-pkg-shadow-n4-bad", "go", "sec", True, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func authorize(w http.ResponseWriter, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"no\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "api/local.go": (
                "package api\n"
                "import \"net/http\"\n"
                "func authorize(r *http.Request) { _ = r }\n"
            ),
            "api/routes.go": (
                "package api\n"
                "import \"net/http\"\n"
                "func register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) { authorize(r) })\n"
                "}\n"
            ),
        }, expected_rules=("SEC_APP_BOLA_MISSING_AUTHZ",), expected_count=1),
        BenchCase("go-sec-bola-chained-call-n6-bad", "go", "sec", True, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func CheckOwner(w http.ResponseWriter, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"no\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "routes.go": (
                "package main\n"
                "import \"net/http\"\n"
                "func (s *Srv) register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) { s.auth.CheckOwner(r) })\n"
                "}\n"
            ),
        }, expected_rules=("SEC_APP_BOLA_MISSING_AUTHZ",), expected_count=1),
        BenchCase("go-sec-bola-import-alias-n9-ok", "go", "sec", False, {
            "auth/authz.go": (
                "package auth\n"
                "import \"net/http\"\n"
                "func CheckOwner(w http.ResponseWriter, r *http.Request, owner_id string) bool {\n"
                "    if owner_id == \"\" {\n"
                "        http.Error(w, \"no\", http.StatusForbidden); return false\n"
                "    }\n"
                "    return true\n"
                "}\n"
            ),
            "routes.go": (
                "package main\n"
                "import (\n"
                "    \"net/http\"\n"
                "    authx \"app/auth\"\n"
                ")\n"
                "func register() {\n"
                "    http.HandleFunc(\"GET /orders/{id}\",\n"
                "        func(w http.ResponseWriter, r *http.Request) {\n"
                "            if !authx.CheckOwner(w, r, r.PathValue(\"id\")) { return }\n"
                "        })\n"
                "}\n"
            ),
        }),
        BenchCase("rs-sec-bola-import-alias-n9-ok", "rust", "sec", False, {
            "auth/authz.rs": (
                "pub fn check_owner(actor_id: &str) -> Result<(), &'static str> {\n"
                "    if actor_id.is_empty() { return Err(\"StatusCode::FORBIDDEN\"); }\n"
                "    Ok(())\n"
                "}\n"
            ),
            "routes.rs": (
                "use crate::auth::authz as a;\n"
                "#[get(\"/orders/{id}\")]\n"
                "pub async fn get_order(id: String) { let _ = a::check_owner(&id); }\n"
            ),
        }),
        BenchCase("java-sec-spring-preauth-before-getmapping-n5b-ok", "java", "sec", False, {
            "OrderController.java": (
                "public class OrderController {\n"
                "    @PreAuthorize(\"hasRole('ADMIN')\")\n"
                "    @GetMapping(\"/orders/{id}\")\n"
                "    public String get(String id) { return id; }\n"
                "}\n"
            ),
        }),
        BenchCase("java-be-if-before-close-x1-ok", "java", "be", False, {
            "Reader.java": (
                "import java.io.*;\n"
                "public class Reader {\n"
                "    public int readOne(String p, boolean flag) throws Exception {\n"
                "        if (flag) { log(); }\n"
                "        FileInputStream fis = new FileInputStream(p);\n"
                "        fis.close();\n"
                "        return 0;\n"
                "    }\n"
                "}\n"
            ),
        }),
        BenchCase("go-be-const-zero-mul-timeout-c5c-bad", "go", "be", True, {
            "client.go": (
                "package main\n"
                "import (\"net/http\"; \"time\")\n"
                "const defaultTimeout = time.Second * 0\n"
                "var c = &http.Client{Timeout: defaultTimeout}\n"
            ),
        }, expected_rules=("BE_GO_UNHANDLED_ERR_OR_GOROUTINE",), expected_count=1),
        BenchCase("rs-be-conditional-drop-await-d4c2-bad", "rust", "be", True, {
            "state.rs": (
                "pub async fn update(m: &std::sync::Mutex<i32>, cond: bool) {\n"
                "    let g = m.lock();\n"
                "    if cond { drop(g); }\n"
                "    do_io().await;\n"
                "}\n"
            ),
        }, expected_rules=("BE_UNCLOSED_RESOURCE_OR_LEAK",), expected_count=1),
        BenchCase("rs-be-closure-drop-await-e7v2b-bad", "rust", "be", True, {
            "state.rs": (
                "pub async fn update(m: &std::sync::Mutex<i32>) {\n"
                "    let g = m.lock();\n"
                "    let _f = || drop(g);\n"
                "    do_io().await;\n"
                "}\n"
            ),
        }, expected_rules=("BE_UNCLOSED_RESOURCE_OR_LEAK",), expected_count=1),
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
        if c.gate in {"sec", "be", "db", "ui", "ai", "rel", "test"}:
            mod = {
                "sec": sec_gate, "be": be_gate, "db": db_gate,
                "ui": ui_gate, "ai": ai_gate, "rel": rel_gate, "test": test_gate,
            }[c.gate]
            rep = mod.check_path_report(base, lang="en")
            got_rules = {f.rule_id for f in rep.findings}
            if c.expected_fail:
                failed = rep.status == "FAIL"
                if c.expected_rules:
                    failed = failed and got_rules == set(c.expected_rules)
                if c.expected_count is not None:
                    failed = failed and len(rep.findings) == c.expected_count
            else:
                failed = rep.status != "PASS" or bool(rep.findings)
        elif c.gate == "doc":
            failed = bool(doc_gate.check_repo(base, lang="en"))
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
    lang_counts: dict[str, dict[str, int]] = {}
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
        lc = lang_counts.setdefault(c.lang, {"tp": 0, "fp": 0, "tn": 0, "fn": 0})
        for bucket in (dc, lc):
            if c.expected_fail and got_fail:
                bucket["tp"] += 1
            elif c.expected_fail and not got_fail:
                bucket["fn"] += 1
            elif not c.expected_fail and got_fail:
                bucket["fp"] += 1
            else:
                bucket["tn"] += 1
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
        "by_lang": {
            lg: {
                **cnt,
                "recall": round(cnt["tp"] / max(1, cnt["tp"] + cnt["fn"]), 4),
                "precision": round(cnt["tp"] / max(1, cnt["tp"] + cnt["fp"]), 4),
            }
            for lg, cnt in sorted(lang_counts.items())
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
        lang_parts = [
            (
                f"{lg}=R:{st['recall']}/P:{st['precision']}"
                f"(n={st['tp'] + st['fp'] + st['tn'] + st['fn']})"
            )
            for lg, st in rep.get("by_lang", {}).items()
        ]
        if lang_parts:
            print(f"[LANG] {' | '.join(lang_parts)}")
    return 0 if rep["fn"] == 0 and rep["fp"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

