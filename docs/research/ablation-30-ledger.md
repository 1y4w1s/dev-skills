---
doc_type: reference
status: active
lang: zh-CN
source_files:
  - scripts/ablation_bench.py
  - scripts/ui_runtime_probe.py
  - tests/test_ablation_bench.py
---

# 32 用例跨语言消融基准账本（v2 Tiered Engine）

1. **Start time**: 2026-12-04 11:32 CST
2. **Initial purpose**: 验证 v2 四层门禁体系在 Python / TypeScript / SQL / Go / Rust / Markdown 跨语言 32 用例（20 缺陷正样本 + 12 误报防线负样本）上的召回率、精确率与误报率，提供可由外部评审复现的消融账本。
3. **Strategy**: 对比 Baseline（ruff check --select E,F,S,B 通用静态检查实测）与 v2 Tiered Gates（`sec_gate` + `be_gate` + `db_gate` + `doc_gate` + `heavy_sandbox` + `repo_index`）在 `scripts/ablation_bench.py` 上的实测输出。
4. **Checklist**:
- [x] 覆盖 Python / TS / SQL / Go / Rust / Markdown 六类语言与 SEC / BE / DB / DOC / Heavy 五个领域。
- [x] 纳入跨文件 BOLA、`dict.get()` 误报防线、跨函数 N+1、`/readyz` 假仪表与 SQLite/PG 迁移回放用例。
- [x] 运行 `python scripts/ablation_bench.py` 与 `pytest tests/test_ablation_bench.py`。
5. **Result**:
   - **Baseline（ruff check --select E,F,S,B）**: Recall = `0.4500`，Precision = `0.7500`。
   - **v2 Tiered Gates**: **32 cases · TP=20, FP=0, TN=12, FN=0 · Recall=`1.0000` · Precision=`1.0000` · FPR=`0.0000`**。
   - **Verification**: `scripts/ablation_bench.py` 退出码 0；`pytest tests/test_ui_runtime_probe.py tests/test_ablation_bench.py` **6 passed in 2.89s**。
6. **Decision**:
   - **Action**: 账本与复现脚本已固化至 `scripts/ablation_bench.py` 与 `tests/test_ablation_bench.py`，可供外部评审独立重跑核验。

- P0 Hardening: synced SSoT counts, Hook/dir parity, FQN repo_index, copytree mutation sandbox, and AST fixer.
- P1 Hardening: replaced hardcoded `baseline_recall: 0.0` with measured `ruff (E,F,S,B)` baseline (`recall=0.45`, `precision=0.75`).
