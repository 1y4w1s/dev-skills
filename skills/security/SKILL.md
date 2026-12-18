---
name: security
description: Security & AppSec engineering skill covering AI/Agent/MCP trust boundaries, GitHub Actions & package supply-chain hardening, SSRF/traversal/deserialization/injection/crypto-JWT-CORS boundaries, sec_gate.py, and L3C-SEC-01..06.
---

# Security & AppSec Skill (`security`)

## Ownership & Authoritative Split
- **Owns**: CI/CD workflow & supply-chain hardening (`SEC_GHA_*`, `SEC_SUP_*`), AI/Agent/MCP trust boundaries (`SEC_MCP_*`, `SEC_AI_*`), AppSec boundary invariants (`SEC_APP_*`: SSRF redirects/IPs, path traversal/archive slip, deserialization/eval, SQL/command injection, CSPRNG/HMAC/JWT/CORS), `scripts/sec_gate.py`, and `L3C-SEC-01..06`.
- **Authoritative Split (Zero Dual-Authority)**:
  - `backend` owns RFC 9457 contracts, idempotency, distributed locks, bounded HTTP timeouts (`be_gate.py`), and handler-level BOPLA/BOLA business logic. Dual-load `backend` + `security` when hardening APIs.
  - `frontend` owns DOM XSS/CSP/CSRF, `target="_blank"`, `javascript:` hrefs, and `ui_gate.py`.
  - `arch` owns system topology and `BND-xx` inventory; `#6 storage` owns DB schema, pooling, migrations, and read-only Agent DB isolation (`db_gate.py`). Escalate unresolved policy conflicts via `OQ-xx`.
  - **Post-Write Delegation**: zero-dependency launch-blindspot preflight (`.env`/credential ignore, unsafe YAML, wildcard CORS, GHA broad perms) runs in `vibecheck` via `deliver_gate.py check --with-vibecheck`; keep this skill focused on pre-edit trust boundaries & `sec_gate.py` deep AST/supply-chain checks.
- **Precedence**: `Fail-Closed Security & Trust Boundaries > Reliability & Resource Bounds > Clean-Code Subtraction`.

## Honest Static vs. Runtime Coverage Boundary
- `sec_gate.py` statically checks only the enumerated syntactic, AST, and config patterns in its 23 rules (unpinned Actions/composite actions, script injection, unsafe deserialization/eval, SQL/cmd sinks, weak crypto/CORS, hardcoded MCP secrets, and single-hop variable taint). Unlisted variants, multi-hop/cross-module dataflow, and dynamic dispatch are **not** covered.
- Static gates **cannot** verify runtime Indirect Prompt Injection (IPI), semantic BOLA/IDOR authorization logic, DNS rebinding, or compromised-runner build attestations. Always pair `sec_gate.py` with `L3C-SEC-01..06` independent review and runtime isolation.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| MCP servers/clients, OAuth confused deputy, tool poisoning, IPI, IDE config tampering | `skills/security/references/ai-agent-and-mcp-security.md` |
| SSRF, path/symlink/archive traversal, deserialization/eval, SQL/cmd injection, crypto/JWT/CORS | `skills/security/references/app-and-api-boundaries.md` |
| GitHub Actions SHA/permissions/injection, npm/PyPI supply chain, `L3C-SEC-01..06` | `skills/security/references/cicd-and-supply-chain.md` |

## Static Gate & Independent Review
- Run `python scripts/sec_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`).
- Run `L3C-SEC-01..06` (`Writer != Reviewer`) on `Production`/explicit `--review` changes; size threat boundaries from Owner alignment (`Light` solo vs `Production`) and disclose non-static runtime boundaries (`NOT_VERIFIED`) explicitly.
