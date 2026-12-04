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
