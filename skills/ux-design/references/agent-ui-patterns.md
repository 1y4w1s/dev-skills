# Agent UI / UX Patterns (Workbenches, Streaming & HITL)

> **Load when**: designing or auditing AI Agent workspaces, copilot consoles, streaming chat timelines, tool-call inspectors, or approval flows.
> **Do NOT load when**: building static marketing pages or standard CRUD forms.

## 1. Anti-Slop: Escape the Generic Chatbot Clone
- **Workbench, not bubble chat**: Treat an Agent UI as an `Operate` workspace: collapsible thread rail, centered `68-76ch` timeline stream, and an on-demand Artifact/Diff inspector that stays collapsed until a real artifact exists (never render an empty right-hand placeholder).
- **No fake status theater**: Ban `animate-pulse` on finished badges or static avatars; reserve motion for active streaming cursors, progress bars, and real tool transitions.

## 2. Streaming, Scroll & Input Physics
- **Smart Scroll-Lock (Stick-to-Bottom)**: Auto-scroll during streaming ONLY when the user is already near bottom (`<=48px`). The instant the user scrolls up, release auto-scroll immediately and float a `Jump to latest` pill; never fight the user scrollbar.
- **Zero-CLS Incremental Streaming**: Buffer incomplete Markdown fences/tables or reserve stable block bounds so streaming code/diffs do not jump surrounding controls.
- **IME-Safe Composer & Clean Interrupt**: Guard `Enter` submission with `!e.isComposing` (protecting CJK IME), support `@file`/`/cmd` via `role="combobox"`, and wire `Stop` / `Esc` to `AbortController` while preserving partial output.

## 3. Progressive Disclosure for Thinking & Tool Calls
- **Collapse routine reads by default**: Group consecutive read-only tool calls (`read_file`, `grep`, `search`) and reasoning traces into a single-line expandable summary capsule (e.g., `Read 4 files · 1.2s`); never dump 80 lines of raw JSON inline by default.
- **Truthful tool states**: Separate `running`, `done`, and `error` (with exact stderr/cause and retry action) cleanly.

## 4. Human-in-the-Loop (HITL) Approval Cards
- Mutating, destructive, or external actions (shell, file delete, git push, email, payment) MUST render a structured **Approval Card**: 1-line goal + diff/impact preview + explicit parameters + safe-focused `Reject`/`Cancel` separated from `Approve`.
- Reference exemplar: `examples/tier3-agent-workbench/index.html`.
