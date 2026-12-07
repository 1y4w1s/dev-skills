# Root-Cause Checklist & Anti-Patching Guide

> **Load when**: reproduction is flaky/intermittent, root cause spans async/state/environment boundaries, or the first fix attempt failed.
> **Do NOT load when**: a single-line typo or obvious syntax error is already reproduced and verified.

## 1. Anti-Rationalization Red Flags (Stop Before Editing)
- **"Let me try changing X and see if it passes"** -> Missing reproduction or missing hypothesis.
- **"I'll wrap this in try/except and return a default"** -> Masking a bug (`BE_BARE_OR_SILENT_EXCEPT`), not fixing it.
- **"Works on my machine / must be a flaky test"** -> Unchecked environment, cwd, encoding (`cp936` vs `utf-8`), or shared-state leak.
- **"Third patch on the same function"** -> Violates 2-attempt stop-loss; the mental model of the flow is wrong.

## 2. Systematic Isolation Techniques
1. **Binary Search (`git bisect` / Input Halving)**:
   - When a regression appeared between known-good and current HEAD, bisect commits instead of reading 50 files.
   - When a large payload or multi-step pipeline fails, halve inputs or disable stages until the minimal trigger remains.
2. **State & Timing Isolation**:
   - Check shared mutable state (module globals, singletons, uncleaned temp dirs, DB rows leaked between tests).
   - For async/UI races, trace request cancellation (`AbortController`), stale closures, or out-of-order responses.
3. **Boundary & Environment Diffing**:
   - Compare working vs. failing environments explicitly: Python/Node version, `cwd`, env vars, Windows vs. POSIX paths/encodings, and dependency versions.
   - In browser debugging, check persistent client state (`serviceWorker` cache, `localStorage`/`IndexedDB` schema drift) and dev-HMR vs. production-preview build differences (e.g., Tailwind v4 class scanning).
4. **Chesterton's Fence**:
   - Before deleting or bypassing a guard/check during a bugfix, read its surrounding code or `git log -S` to confirm why it existed.
