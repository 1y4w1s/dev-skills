# Change-Impact Matrix by Boundary Type

> **Load when**: modifying shared API contracts, database schemas, shared UI primitives/tokens, or global config/CI pipelines in an existing codebase.
> **Do NOT load when**: adding an isolated leaf function or new standalone file with zero existing callers.

## 1. Boundary Checklist & Required Co-Activated Skills

| Change Type | Must Scan Before Editing | Co-Activate Skills | Reversibility Gate |
|---|---|---|---|
| **Shared Helper / Type** | All `rg` callers, re-exports, dynamic `getattr`/string refs, unit/integration tests | Target domain + `testing` | **Two-Way** if all in-repo callers updated atomically |
| **API Request / Response** | Frontend clients, OpenAPI/schemas, webhooks, SDK/CLI consumers, error codes | `backend` + `frontend` + `testing` | **One-Way** if external/public clients depend on removed/renamed fields |
| **DB Schema / Migration** | ORM models, raw SQL queries, backfill scripts, downgrade/replay parity, indexes | `storage` + `backend` + `testing` | **One-Way** for destructive drops, non-null without default, or type narrowing |
| **Shared UI Component / Token** | All route pages, dark/editorial modes, CSS specificity, KeepAlive duplicate IDs, dual-mounted rail/drawer state, pre-mount jank, responsive test lock-in, `44x44px` hit targets | `ux-design` + `frontend` | **Two-Way** if verified across affected viewports + before/after baseline (`--save`/`--compare`) |
| **Global Config / CI / Env** | `.github/workflows/*`, `pyproject.toml`, `.env*` templates, deploy manifests | `release` + `security` | **One-Way** if secrets, permissions, or release pipelines change |

## 2. Pre-Edit Output Contract (Keep Concise)
Before the first edit on a `change-impact` task, output a compact 3-line summary:
- **Targets & Callers**: `<symbol/file>` -> `<N callers, M tests, K downstream consumers>`
- **Activated Skills**: `<list of co-activated domain skills>`
- **Gate**: `Two-Way (proceeding safely)` or `One-Way (awaiting Owner confirmation: <reason>)`
