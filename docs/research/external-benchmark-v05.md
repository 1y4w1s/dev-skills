---
doc_type: reference
status: active
lang: zh-CN
source_files:
  - scripts/test_gate.py
  - scripts/be_gate.py
---

# 外部高星开源仓库实测基准（v0.5）

Status: amended 2026-12-04

1. **Start time**: 2026-12-02 20:38 CST
2. **Initial purpose**: 在 3 个高星开源仓库上实测 `v0.5` 全链路门禁的耗时、真实检出与误报率。
3. **Strategy**: 浅克隆 Python/TS、Go、Rust 仓库运行门禁，修复暴露出的真实误报并回归验证。
4. **Checklist**:
   - [x] 实测 `fastapi/full-stack-fastapi-template`（`f8c6c14`）、`gin-gonic/gin`（`eb4d4b5`）、`serde-rs/json`（`f51fa15`）
   - [x] 修复 `test_gate` Playwright 解构参数误报（`62 -> 2`）与 `be_gate` `build.rs` 噪音（`15 -> 9`）
5. **Result**:

| 开源仓库 | Commit | 文件数 | 耗时 | 实测结果 |
|---|---|---:|---:|---|
| [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) | `f8c6c14` | 737 | 1.43s | `be_gate`/`contract_gate`/`db_gate`/`ai_gate` 0 误报；`ui_gate` 17、`sec_gate` 53、`rel_gate` 4（`compose.yml` 可变镜像）、`test_gate` 2 |
| [gin-gonic/gin](https://github.com/gin-gonic/gin) | `eb4d4b5` | 99 | 2.62s | `be_gate` `PASS`（0 误报、0 `UNKNOWN`） |
| [serde-rs/json](https://github.com/serde-rs/json) | `f51fa15` | 72 | 0.12s | `be_gate` 跳过 `build.rs` 与 `#[cfg(test)]`，检出 `src/` 内 9 处 `.unwrap()` |

   - **Verification**: `ruff check scripts tests evals` 与 `pytest -q tests/test_be_gate.py tests/test_test_gate.py`（19/19）全绿。
   - **Corroborating links**: `scripts/test_gate.py`、`scripts/be_gate.py`。
6. **Decision**:
   - **Action**: 已修复上述两处误报并在 `README.md` / `README.en.md` 展示外部实测摘要。

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.

## Amendments

- 2026-12-04 · § Result：补充内部业务仓库 [`1y4w1s/vemrel`](https://github.com/1y4w1s/vemrel) 实测基线：`backend/app`（601 文件）`sec_gate` 3 findings（含 `embedder.py:128` 未显式声明 `usedforsecurity=False` 的 `hashlib.md5` 非安全分桶 `SEC_APP_CRYPTO_JWT_CORS`）/ 4 unknowns（均为 `SEC_SSRF_UNVALIDATED_DYNAMIC_URL`）、`be_gate` 91 findings；`desktop`（47 文件 `be_gate`）19 findings。
- 2026-12-05 · § Result：补充 6 个高星外部开源仓挑战实测与端到端盲测记录：
  - [`pallets/click`](https://github.com/pallets/click)（`deliver-gate init` 盲测）：`init` 耗时 `7.79s` 封存 `37` 条历史基线（`25` 项去重），干净状态 `--diff-base auto --profile auto` 耗时 `2.77s` `PASS`，注入 `pickle.loads` + `except Exception: pass` 后 `1.84s` 精准 `FAIL`（仅报新增 2 行）；顺手修复 `init --host auto` 检查 `Path.home` 宿主目录（`8cf2582`）。
  - [`shadcn-ui/taxonomy`](https://github.com/shadcn-ui/taxonomy)（Next.js + Tailwind + Prisma，560 文件，`13.9s`，0 `unknown`）：`ui_gate` 全仓仅 18 条真实命中（`UI_TRANSITION_ALL` 8、`UI_UNSAFE_TARGET_BLANK` 5 等）；暴露并修复 `heavy_sandbox.py` 对 MySQL/Prisma 方言用 SQLite 回放报 `syntax error` 的误判（新增 `_MYSQL_ONLY_RE` 返回 `SKIPPED_MISSING_RUNTIME`）。
  - [`openai/swarm`](https://github.com/openai/swarm)（AI Agent，270 文件，`18.0s`，0 `unknown`）：`ai_gate` 精准检出 `AI_CALL_MISSING_MAX_TOKENS`、`AI_CALL_MISSING_TIMEOUT`、`AI_RAW_JSON_LOADS_LLM` 各 1 条，`be_gate` 检出 10 条吞异常与 4 条可变默认参数。
  - [`fastapi/full-stack-fastapi-template`](https://github.com/fastapi/full-stack-fastapi-template)（752 文件，`15.88s`，0 `unknown`）：暴露并修复 `heavy_sandbox.py` 漏扫 `backend/app/alembic/versions/` 的盲区（新增 `_ALEMBIC_SUBDIRS`，复测从 `N/A` 转为 `PASS` `applied=5` `alembic-ast`）。
  - [`encode/httpx`](https://github.com/encode/httpx)（Python 异步 HTTP 客户端，332 文件，`14.72s`，64 findings）：`be_gate` 对 `BE_HTTP_MISSING_TIMEOUT` 达到 0 误报；`test_gate` 精准命中 36 处 `TEST_REAL_ENV_LEAK`（`Path.home` / `os.path.expanduser`）。
  - [`cli/cli`](https://github.com/cli/cli)（GitHub CLI Go + Workflows，1,999 文件，`37.77s`，68 findings，0 `unknown`）：检出 `SEC_APP_INJECTION_SQL_OR_CMD` 16、`BE_GO_UNHANDLED_ERR_OR_GOROUTINE` 11、`SEC_GHA_UNSAFE_ENV_WRITE` 8、`REL_GHA_SHALLOW_OR_MISSING_TOKEN` 8，整体密度仅 `0.034` 条/文件。
  - [`elk-zone/elk`](https://github.com/elk-zone/elk)（Nuxt/Vue3 应用，939 文件，`24.79s`，51 findings）：`ui_gate` 精准检出 `UI_DIV_CLICK_NO_SEMANTICS` 11、`UI_IMG_MISSING_ALT` 4、`UI_TRANSITION_ALL` 3、`UI_JAVASCRIPT_HREF` 2，无刷屏误报。
- 2026-12-05 · § Result（第二轮重型硬骨头挑战）：
  - [`tokio-rs/axum`](https://github.com/tokio-rs/axum)（Rust Web 框架，348 文件，`22.46s`，81 findings，0 `unknown`）：主要为示例/非测试路径中的 `BE_RUST_UNWRAP_IN_PROD`（63）与 GHA 未固定版本（12）。
  - [`vitejs/vite`](https://github.com/vitejs/vite)（Monorepo 前端构建工具，8,081 文件，`117.22s`，906 findings）：暴露 `rel_gate.py` 扫描 `playground/` 与 Conventional Changelog / 带 emoji 标题导致 **566 条** `REL_CHANGELOG_INVALID_FORMAT` 误报；已在 `scripts/rel_gate.py` 跳过非发布目录的 `CHANGELOG.md` 并兼容前导 emoji 及常见 Conventional Changelog 小节名。
  - [`celery/celery`](https://github.com/celery/celery)（Python 分布式任务队列，2,663 文件，`67.58s`，609 findings）：`be_gate` 高度克制（吞异常 19、可变默认参数 11），主要命中集中在老式测试写法（`TEST_NO_ASSERTION` 206、`TEST_UNREASONED_SKIP` 91、`TEST_SLEEP_WAIT` 85）。
  - [`caddyserver/caddy`](https://github.com/caddyserver/caddy)（Go HTTP/TLS 服务器，667 文件，`24.94s`，121 findings，0 `unknown`）：`be_gate` Go 规则仅 4 条 `BE_GO_UNHANDLED_ERR_OR_GOROUTINE`，无并发基础设施误报。
- 2026-12-06 · § Result（`eval_corpus.py --mode external --max-repos 5 --json` 自动化外部基线）：修复 `scanned_files` 读取与克隆重试后，5/5 仓库全部完成全门禁评测，合计扫描 `2,211` 文件、`267` findings，整体密度 **`0.1208` 条/文件**，单仓全门禁 `p50_ms = 10639.54`、`p95_ms = 22803.73`；分仓为 `fastapi/full-stack-fastapi-template`（`f8c6c14`，`753` 文件，`74` findings，`0.0983`/文件，`15.40s`）、`gin-gonic/gin`（`eb4d4b5`，`255` 文件，`26` findings，`0.1020`/文件，`10.46s`）、`serde-rs/json`（`f51fa15`，`146` 文件，`34` findings，`0.2329`/文件，`8.97s`）、`pallets/click`（`pinned-v05`，`497` 文件，`105` findings，`0.2113`/文件，`22.80s`）、`shadcn-ui/taxonomy`（`pinned-v05`，`560` 文件，`28` findings，`0.0500`/文件，`10.64s`）。
- 2026-12-06 · § Result（本地守护进程 & `vemrel` 实测）：`deliver_daemon` 在本仓 `--diff-base HEAD` 下冷扫 `3822.47ms` → 热缓存 `218.88ms`（提速 `17.5x`）；`D:\MyPrograms\vemrel`（`--diff-base HEAD --profile auto`）实测 `PASS`（`9` 文件，`0` findings，`0` unknowns，`20.85s`）。
