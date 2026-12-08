# L3c Independent UI Reviewer Checklist

> **Load when**: acting as an independent UI/frontend reviewer (Writer != Reviewer) auditing changes that cannot be settled by L3a static `ui_gate.py` or L3b `ui_runtime_probe.py`.
> **Do NOT load when**: writing initial code or running automated gate scripts only.

## 1. Contextual Rules Explicitly Owned by L3c (Not Enforced by Static Regex)
These rules are intentionally kept out of `scripts/ui_gate.py` because static syntax cannot reliably separate intent from false positives:

| Check ID | What the Independent Reviewer Verifies | Pass Bar |
|---|---|---|
| `L3C_EASE_IN_ENTER` | Entrance animations/transitions (modals, drawers, popovers, toasts) do not use `ease-in`; exits, `:hover`/`:focus`, and infinite spinners may use appropriate curves | Zero sluggish `ease-in` entrances |
| `L3C_STATIC_PULSE` | `animate-pulse` is used only on genuine loading skeletons (`aria-busy="true"` / placeholder state), never on static `"System Operational"` / `"Live"` badges | Zero decorative pulse on static status |
| `L3C_HEAVY_FONT_WEIGHT` | UI headings and CJK copy avoid 800/900 (`font-extrabold`/`font-black`) that muddy strokes; Latin brand wordmarks and `@font-face` declarations remain allowed | Zero muddy 800/900 UI headings or CJK copy |
| `L3C_SURFACE_MODE` | Page matches exactly one Surface Mode (`Persuade` / `Operate` / `Read` / `Experience`) and cites applicable `SM-xx` baseline IDs (`surface-modes.md`); real product UI embedded in `Persuade` is valid evidence (`L3C_REAL_ASSETS`) | Consistent hierarchy & chrome |
| `L3C_REAL_ASSETS` | Corporate/marketing visuals use real product captures, authentic photography, or clear diagrams—never empty neon gradient blobs | Zero synthetic AI-slop hero fills |
| `L3C_SIX_STATES` | Async data views handle `idle`, `loading`, `empty`, `partial`, `error` (with recovery action), and `success`, plus `AbortController` race cancellation | No dead-end error or stale overwrite |
| `L3C_UNKNOWN_STATIC` | Every `[UNKNOWN]` item emitted by `scripts/ui_gate.py` (`v-bind`/`{...props}` dynamic `alt`, mixed-unit `calc()`, `var(--*)` transition property/duration or `scale(var(--*))`) is explicitly verified in source or L3b Chromium | Zero unreviewed `UNKNOWN` static gaps |
| `L3C_INTERACTION_FLOW` | Interactive views satisfy `interaction-flow.md`: background `inert` on modals, close/delete/retry never drops focus to `document.body`, `Back` after cancel changes state, zero duplicate row stops, focus not obscured by sticky chrome | All 5 rubric checks pass |
| `L3C_COMPONENT_DATA_FLOW` | Data-driven views satisfy `component-data-flow.md`: single truth for derived/aggregate counts & drafts, discriminated status, boundary parsing + row-level partial resilience, read-read & read-write race guards, constrained composition, viewport-independent bounded DOM (`visibleRows + overscan`), stable keys & virtual focus pin | Score `>= 90` on §5 rubric |
| `L3C_RENDERING_PERFORMANCE` | Pages satisfy `rendering-performance.md`: discoverable `fetchpriority="high"` LCP media without `loading="lazy"`, container-level reserved geometry (`CLS <= 0.1` incl. in-viewport async/list settlement), chunked interactions & lazy mounts (`INP <= 200ms`), zero layout thrashing, system/subsetted CJK + lazy modules, 0 idle `will-change` & `<= 2` preloads | Score `>= 90` on §6 rubric (N/A normalized) |
| `L3C_TESTING_STRATEGY` | Frontend tests satisfy `testing-and-gates.md`: semantic locators, zero internal-projection (`data-phase`) coupling, zero sleeps, boundary mocks, reversed/repeated isolation, full action-matrix negative paths, and `--require-runtime` | Score `>= 90` on §6 rubric |
| `L3C_FRONTEND_SECURITY` | Apps handling untrusted input/links/auth satisfy `security-boundaries.md`: DOM allowlist sanitization (zero regex XSS stripping), strict URL protocol allowlist, `noopener noreferrer`, no `localStorage` tokens, non-GET + CSRF header/token, `postMessage` exact `event.origin` check, zero `eval` | Score `>= 90` on §5 red-team rubric |
| `L3C_I18N_COMPAT` | Multi-locale / cross-browser apps satisfy `i18n-and-compat.md`: native `Intl` + `Segmenter` in UI & storage, synced `<html lang>`, German `+30%+` expansion `0px` overflow, logical CSS + outer `<pre dir="ltr">` RTL isolation, `200%` root-font zoom (`min-height`/wrap) & `320px` reflow, `100svh`/`100dvh`/`fixed inset:0`, mobile `>= 16px` inputs, zero UA sniffing | Score `>= 90` on §5 rubric (N/A normalized) |
| `L3C_ANTI_SLOP` | Page passes `skills/ux-design/references/anti-slop.md` and `ui_gate.py --doctrine` warnings (`--doctrine` covers `html/css/scss/vue` plus `.tsx`/`.jsx` class-token checks; inline styles and visuals are audited in L3c; `Persuade`/`Read` `h1 > 20px` may be `WAIVED`) | Zero unwaived `anti-slop.md` defects |
| `L3C_SCREENSHOT_AUDIT` | Verify `ui_runtime_probe.py --require-runtime` across `1440x900`/`820x900`/`375x812`/`320x568` + `reduced-motion` viewports (plus visual screenshot inspection when a browser screenshot tool is available in the host) to catch collapse, CJK orphans, and hover/focus contrast | `ui_runtime_probe` 5/5 viewports PASS |

## 2. Mandatory Review Output Artifacts
Every L3c review must produce **both** tables below citing exact `file:line`, observed behavior, and L3a/L3b status (`SKIPPED_MISSING_RUNTIME` must be stated explicitly, never treated as PASS):

### Before / After Findings
| Before | After | Why |
|---|---|---|
| `file:line` — concrete defect | exact fix applied | user-visible or measurable impact |

### Anti-Slop & Probe Checklist (`anti-slop.md`)
| Check | Status (`PASS` / `WAIVED (<reason>)` / `NOT_VERIFIED`) | Evidence / `--doctrine` Ref |
|---|---|---|
| `anti-slop.md` §1 (Heading/Card/Kicker/Numbering/Emoji/Palette) | `PASS` | `ui_gate.py --doctrine` + visual check |
| `ui_runtime_probe.py` (L3b Live DOM) | `PASS` or `NOT_VERIFIED (SKIPPED_MISSING_RUNTIME)` | exit code + viewport summary |
