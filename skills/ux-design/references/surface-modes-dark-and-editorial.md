# Extended Surface Baselines (`SM-09`–`SM-15`)

> **Load when**: implementing or auditing `SM-09`–`SM-15` (analytics dashboards, AI/Diff workbenches, issue triage, experience portfolios, dark overlays, state matrices, or `390/375px` mobile touch).
> **Do NOT load when**: choosing general Surface Mode or `SM-01`–`SM-08` (use `surface-modes.md`).

## 1. Cross-Cutting Coverage Matrix
- **Composition (`SM-01`–`SM-12`)**: Operate 7, Persuade 2, Read 2, Experience 1 (Light 10 / Dark 2).
- **Overlay / State Matrix / Narrow Touch**: `SM-13` (dark Operate `⌘K` & confirm) · `SM-14` (light Operate Empty/Skeleton/Error/Partial/Dirty) · `SM-15` (`390×844` mobile touch).

## 2. Extended Baseline Registry (`SM-09`–`SM-15`)

| ID | Mode · Theme | Archetype | Core Transferable Invariants (Token-Referenced) | Viewports |
|---|---|---|---|---|
| `SM-09` | Operate · Light | Analytics Dashboard | `canvas-cool` + hairline white cards; unified 4-cell KPI strip (no sparklines); primary trend (`<=8%` gradient on 1 curve); linear Y-axis ticks; bottom split stacked bars + Top-N bars | 1440/820 |
| `SM-10` | Operate · Light | AI Agent & Diff | Monochrome `1.5px` SVG icons, ghost actions, monochrome active pills, circular submit button, claim-level citations; `43/57` split (slide-over history drawer) with unified Diff+Checks+Review card (confirm -> pending -> undo) + evidence drawer; single topbar switcher at `<=960px` | 1440/820 |
| `SM-11` | Operate · Light | Issue Triage & Sprint | High-density 3-col grouped list + right inspector over sparse Kanban cards; `44px` rows (`16px` SVG priority + ID + title + borderless dot tag + avatar) + left selected rail; inline properties (no bottom banners); `>=3:1` segmented controls; `360px` drawer at `<=860px` | 1440/820 |
| `SM-12` | Experience · Light | Portfolio Specimen | `canvas-white` `1120px` Swiss rail + `2×2` specimen gallery (`2:1` desktop, `16/9.5` at `<=860px`) + notes/contact split; alternate `obsidian` and `canvas-cool` frames with shared micro-header bars (`52%–68%` stage fill); `>=3:1` light & dark hover borders; zero orphan lines (`>=8px` safety margin) | 1440/820 |
| `SM-13` | Operate · Dark | Overlay (`⌘K` & Confirm) | Soft dim scrim + `<=4px` backdrop blur; solid `obsidian-elevated` + `0.18` hairline; `<=580px` palette & `460px` destructive confirm modal | 1440/820 |
| `SM-14` | Operate · Light | State Matrix & Dirty Data | `0px` shift across states; distinct Empty vs `3px` crimson Error vs local Partial; `9px`/`7px` graphite skeleton; `<=860px` inline column fold | 1440/820 |
| `SM-15` | Operate · Light | Mobile Narrow & Touch (`390/375`) | Full-bleed `64px` 2-line hairline list + `<=82vh` bottom sheet; `>=44×44px` touch floor; dual-ring focus; safe-area insets; zero overflow | 390/375 |

## 3. Extended Invariants (`SM-13`–`SM-15`)
- **`SM-13` Overlay**: suppress background noise without double-ring/inner-glass overhead; `<=580px` palette with context pill, distinct `2px` straight left selected rail vs hover, `:focus-within` search rule, bordered `<kbd>` keycaps; `460px` destructive modal with title warning icon, 3-row impact metadata, `>=3:1` dark control borders, `>=4.5:1` placeholder, `54px` action footer.
- **`SM-14` State Matrix & Dirty Data**:
  - Lock KPI strip and row heights across states (`0px` shift); unboxed centered Empty + reset CTA; Error left `3px` crimson rail + structured mono diagnostic code + retry; Partial toolbar chip + `>=24px` in-cell retry (no full-width banner).
  - Pure neutral graphite (`0.085`/`0.055`) `9px`/`7px` skeleton bars (`prefers-reduced-motion` static); fold secondary columns inline on every row at `<=860px`, clamp dirty titles to 2 lines, omit letter-monogram avatars beside full names.
- **`SM-15` Mobile Narrow & Touch**:
  - Enforce `>=44×44px` hard floor on mobile rows, nav, close/back, and footer actions (any compact `36–43px` non-primary pill with `data-compact-target` and `>=8px` gap must also be registered in `.ui-waivers.json` per `color-and-type.md` §3).
  - Dual-ring `:focus-visible` on dark solid primary buttons, `viewport-fit=cover` + `env(safe-area-inset-bottom)` on bottom bars/sheets, zero horizontal overflow at `375`/`390px`.
