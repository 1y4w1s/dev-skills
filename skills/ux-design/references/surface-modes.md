# Surface Modes & Core Baselines (`SM-01`–`SM-08`)

> **Load when**: choosing a Surface Mode (`Persuade`/`Operate`/`Read`/`Experience`), deciding `Refinement` vs `Redesign`, or building `SM-01`–`SM-08` (for `SM-09`–`SM-15` load `surface-modes-dark-and-editorial.md`).
> **Do NOT load when**: only fixing a JS bug, async race, or CSS animation curve.

## 1. Four Mutually Exclusive Surface Modes
Pick **one** mode per surface (a single company can have a `Persuade` marketing site, an `Operate` workspace app, and a `Read` docs portal—never mix their rules on the same screen; embedding real product UI inside `Persuade` as evidence is allowed under `L3C_REAL_ASSETS`):

| Mode | Typical Surfaces | Density & Chrome | Visual & Motion Stance |
|---|---|---|---|
| **Persuade** | Landing, pricing, product launch, corporate site | Generous whitespace, strong hero focal point, 1 clear CTA per viewport | Real product visuals or authentic photography; deliberate entrance only on first view |
| **Operate** | Dashboards, editors, admin panels, SaaS tools | High information density, quiet Inverted-L chrome, muted borders | Zero decorative fluff; instant keyboard/list actions; tabular numerals on metrics/tables |
| **Read** | Docs, articles, changelogs, legal/guides | Single calm reading column (`60ch–72ch` Latin, `34–42` CJK chars/line; quiet nav/TOC rails excluded) | Typography hierarchy carries the page; zero distracting motion or competing cards |
| **Experience** | Portfolios, interactive showcases, galleries | Editorial composition, bespoke pacing | Intentional craft and tactile feedback, still bounded by Accessibility precedence #1 |

## 2. Refinement vs. Redesign & Hierarchy Order
- **Refinement** (existing product with working visual identity): preserve incumbent tokens, font family, and layout skeleton; fix hierarchy, contrast, spacing drift, and broken states without smuggling in a second aesthetic.
- **Redesign** (explicitly requested or legacy UI beyond repair): replace the visual system cleanly at the token layer first; never leave half the page in old chrome and half in new cards.
- **Hierarchy Diagnostic Order**: (1) Information hierarchy -> (2) Spacing & 4px alignment (optical tokens in `color-and-type.md` §3) -> (3) Typography & CJK line-height -> (4) Color & surface separation -> (5) Real imagery & quiet 1px depth.

## 3. Core Baseline Registry (`SM-01`–`SM-08`)
All baselines reference shared tokens in `color-and-type.md` §3 (`SM-09`–`SM-15` live in `surface-modes-dark-and-editorial.md`):

| ID | Mode · Theme | Archetype | Core Transferable Invariants (Token-Referenced) | Viewports |
|---|---|---|---|---|
| `SM-01` | Operate · Light | Dense Queue & Table | Compact topbar + single unified hairline KPI strip (KPI `<=1.6x` body) + `13px` table body; `6px` healthy dot + secondary ink, reserving semantic color for anomalies and selected rail | 1440/820 |
| `SM-02` | Persuade · Dark | Developer Landing | Centered focal hero with balanced CJK clause breaks; single CLI/code showcase with status footer; borderless numbered proof sections (never multi-col colored boxes collapsing at `820px`) | 1440/820 |
| `SM-03` | Read · Warm | Technical Docs | `canvas-paper` + warm charcoal ink, serif CJK headings + `15.5px / 1.82` sans prose, 3-col wide grid (nav + `660px` prose + TOC, collapsing TOC at `compact-desktop`), borderless callouts, hairline tables | 1440/820 |
| `SM-04` | Persuade · Light | Developer Pricing | `canvas-white` hairline rail aligning topbar and pricing grid; elevated recommended tier; optical weight balance between CJK prices and numerals; keep 3 cols at `820px` | 1440/820 |
| `SM-05` | Operate · Light | Settings & API Keys | `canvas-white` left nav flush on topbar rail + split-row sections; uniform `compact` (`32px`) controls; never stack two gray header bands; calm danger zone | 1440/820 |
| `SM-06` | Operate · Dark | Trace Waterfall | `obsidian-base` neutral canvas; desaturated mineral span hues reserving crimson for errors; left-aligned summary cells, linear grid rulers, hairline inspectors | 1440/820 |
| `SM-07` | Read · Light | Product Changelog | `canvas-white` chronological 2-col grid (meta + vertical timeline rail); inline benchmark specimens; 3-level scannable tags + real `<kbd>` keycaps | 1440/820 |
| `SM-08` | Operate · Light | Auth & Entry | Centered borderless `canvas-white` column (`<=360px`) with uniform `default` (`38px`) controls and `:focus-visible` rings; omit unrelated cluster stats | 1440/820 |
