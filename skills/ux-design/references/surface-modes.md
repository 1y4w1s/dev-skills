# Surface Modes & Verified Baselines

> **Load when**: choosing a Surface Mode (`Persuade`/`Operate`/`Read`/`Experience`), deciding `Refinement` vs `Redesign`, or implementing/auditing a verified UI archetype (`SM-01`–`SM-15`).
> **Do NOT load when**: only fixing a JS bug, async race, or CSS animation curve.

## 1. Four Mutually Exclusive Surface Modes
Pick **one** mode per surface (a single company can have a `Persuade` marketing site, an `Operate` workspace app, and a `Read` docs portal—never mix their rules on the same screen; embedding real product UI inside `Persuade` as evidence is allowed under `L3C_REAL_ASSETS`):

| Mode | Typical Surfaces | Density & Chrome | Visual & Motion Stance |
|---|---|---|---|
| **Persuade** | Landing, pricing, product launch, corporate site | Generous whitespace, strong hero focal point, 1 clear CTA per viewport | Real product visuals or authentic photography; deliberate entrance only on first view |
| **Operate** | Dashboards, editors, admin panels, SaaS tools | High information density, quiet Inverted-L chrome, muted borders | Zero decorative fluff; instant keyboard/list actions; tabular numerals on metrics/tables |
| **Read** | Docs, articles, changelogs, legal/guides | Single calm reading column for primary prose (`60ch–72ch` Latin, `34–42` CJK chars/line; quiet nav/TOC rails excluded) | Typography hierarchy carries the page; zero distracting motion or competing cards |
| **Experience** | Portfolios, interactive showcases, galleries | Editorial composition, bespoke pacing | Intentional craft and tactile feedback, still bounded by Accessibility precedence #1 |

## 2. Refinement vs. Redesign (Never Half-Patch)
- **Refinement** (existing product with working visual identity): preserve the incumbent token system, font family, and layout skeleton; fix hierarchy, contrast, spacing drift, and broken states without smuggling in a second aesthetic.
- **Redesign** (explicitly requested or legacy UI beyond repair): replace the visual system cleanly at the token layer first; never leave half the page in old chrome and half in new cards.

## 3. Hierarchy Diagnostic Order
Fix visual defects in this sequence (later layers cannot rescue broken earlier layers):
1. **Information hierarchy** (what is the single primary action or takeaway?)
2. **Spacing & alignment** (snap layout `padding`/`margin`/`gap` to 4px scale; optical tokens live in `color-and-type.md` §3; never use ad-hoc negative margins for layout—optical edge alignment must be an explicit named offset)
3. **Typography** (size, weight, contrast, CJK line-height)
4. **Color & surface separation** (neutral surfaces; chrome accent for primary CTA/active/anomalies; data-encoding colors carry semantic meaning)
5. **Real imagery & depth** (real screenshots/photos, subtle 1px borders or quiet elevation—never heavy drop-shadow stacks)

## 4. Verified Surface Baselines (ID-Indexed Registry)
All baselines reference shared tokens, control density tiers (`compact`/`default`/`touch`), and breakpoints in `color-and-type.md` §3; CSS & motion implementation mechanics live in `skills/frontend/references/state-and-resilience.md` and `motion-physics.md`.

### 4.1 Cross-Cutting Coverage Matrix
- **Composition**: Covered (`SM-01`–`SM-12`: Operate 7, Persuade 2, Read 2, Experience 1; Light 10 / Dark 2).
- **Overlay (z-axis `⌘K` / Modal / Confirm)**: Covered (`SM-13` — dark Operate target).
- **State Matrix (Empty / Skeleton / Error / Partial / Dirty Data)**: Covered (`SM-14` — light Operate target).
- **Narrow / Touch Translation (`390×844` & `44px` exception)**: Covered (`SM-15` — mobile narrow/touch baseline).

### 4.2 Baseline Registry (`SM-01`–`SM-15`)

| ID | Mode · Theme | Archetype | Core Transferable Invariants (Token-Referenced) | Viewports |
|---|---|---|---|---|
| `SM-01` | Operate · Light | Dense Queue & Table | Compact topbar + single unified hairline KPI strip (zero floating shadows, KPI `<=1.6x` body) + `13px` table body text; healthy status as `6px` dot + secondary ink, reserving semantic color for anomalies and selected-row rail | 1440/820 |
| `SM-02` | Persuade · Dark | Developer Landing | Centered focal hero with balanced CJK clause breaks; single monochrome-dominant CLI/code showcase with integrated status footer; borderless numbered proof sections (never multi-column colored boxes collapsing at `820px`) | 1440/820 |
| `SM-03` | Read · Warm | Technical Docs | `canvas-paper` + warm charcoal ink, serif CJK display headings + `15.5px / 1.82` sans prose (`color-and-type.md` §2), 3-column wide grid (nav + `660px` prose + TOC, collapsing TOC at `compact-desktop`), borderless left-accent callouts, hairline tables | 1440/820 |
| `SM-04` | Persuade · Light | Developer Pricing | `canvas-white` hairline rail aligning topbar and pricing grid; elevated recommended tier with baseline-aligned titles/prices/CTAs; optical weight balance between CJK text prices and numerals; sans CJK helper notes (tabular numerals on numbers); keep 3 columns at `820px` | 1440/820 |
| `SM-05` | Operate · Light | Settings & API Keys | `canvas-white` left nav flush on topbar rail + split-row sections (`label/hint` left, unified hairline panel right); uniform `compact` (`32px`) controls; never stack two gray header bands; calm white danger zone with subtle red border | 1440/820 |
| `SM-06` | Operate · Dark | Trace Waterfall | `obsidian-base` neutral canvas (no blue-slate); desaturated mineral span hues reserving saturated crimson for errors; left-aligned summary cells (no wide `space-between` voids), linear grid rulers, inline duration labels, hairline inspectors | 1440/820 |
| `SM-07` | Read · Light | Product Changelog | `canvas-white` chronological 2-column grid (meta + vertical timeline rail with node dots); inline benchmark specimens (explicit delta + quiet footer); 3-level scannable change tags + real `<kbd>` keycaps (never warm paper) | 1440/820 |
| `SM-08` | Operate · Light | Auth & Entry | Centered borderless `canvas-white` column (`<=360px`, optical upward bias) with uniform `default` (`38px`) controls and clear `:focus-visible` rings; strict pre-login hygiene (omit unrelated cluster stats; keep auth-only aids like copyable CLI chip) | 1440/820 |
| `SM-09` | Operate · Light | Analytics Dashboard | `canvas-cool` + hairline white cards; unified 4-cell KPI strip (no decorative sparklines); primary trend chart (`<=8%` gradient fill on 1 curve only); strictly linear Y-axis ticks on evenly spaced gridlines; bottom split pairing stacked bars with relative-duration Top-N bars | 1440/820 |
| `SM-10` | Operate · Light | AI Agent & Diff | No rigid bordered form buttons; `1.5px` monochrome SVG icons, borderless ghost actions, monochrome active pills, circular submit button, claim-level citations; `43/57` split (slide-over history drawer) with unified Diff+Checks+Review card (confirm → pending → undo) + co-visible evidence drawer; single topbar switcher at `<=960px` | 1440/820 |
| `SM-11` | Operate · Light | Issue Triage & Sprint | High-density 3-col grouped list + right inspector over sparse Kanban cards; `44px` rows (`16px` shape+color SVG priority + ID + title + borderless dot tag distinct from priority hue + avatar) + left selected rail; inline properties + checklist + activity (no bottom banners); `>=3:1` segmented controls; `360px` drawer at `<=860px` | 1440/820 |
| `SM-12` | Experience · Light | Portfolio Specimen | `canvas-white` `1120px` Swiss rail + `2×2` visual specimen gallery (`2:1` desktop, `16/9.5` at `<=860px`) + notes/contact split; alternate `obsidian-base`/`obsidian-elevated` and `canvas-cool`/`canvas-white` frames with shared micro-header bars (`52%–68%` stage fill); `>=3:1` light & dark hover borders; zero orphan lines (`>=8px` single-line safety margin) | 1440/820 |
| `SM-13` | Operate · Dark | Overlay (`⌘K` & Confirm) | Soft dim scrim + `<=4px` backdrop blur; solid `obsidian-elevated` + `0.18` hairline; `<=580px` palette & `460px` destructive confirm modal (details in §4.3) | 1440/820 |
| `SM-14` | Operate · Light | State Matrix & Dirty Data | `0px` shift across states; distinct Empty vs `3px` crimson Error vs local Partial; `9px`/`7px` graphite skeleton; `<=860px` inline column fold (details in §4.3) | 1440/820 |
| `SM-15` | Operate · Light | Mobile Narrow & Touch (`390/375`) | Full-bleed `64px` 2-line hairline list + `<=82vh` bottom sheet; `>=44×44px` touch floor; dual-ring focus; safe-area insets; zero overflow (details in §4.3) | 390/375 |

### 4.3 Extended Invariants (`SM-13` – `SM-15`)
- **`SM-13` Overlay**: suppress background noise without double-ring/inner-glass overhead (restrained shadow); `<=580px` palette with context pill, distinct `2px` straight left selected rail vs subtle hover, `:focus-within` search rule, bordered `<kbd>` keycaps; `460px` two-zone destructive modal with title warning icon, 3-row impact metadata block, `>=3:1` dark control borders, `>=4.5:1` placeholder, dedicated `54px` action footer.
- **`SM-14` State Matrix & Dirty Data**:
  - Lock KPI strip and row heights across all states (`0px` shift loading to live); unboxed centered Empty + single reset CTA; Error left `3px` crimson rail inline fault block + structured mono diagnostic code + copy/retry.
  - Partial toolbar notice chip + `>=24px` in-cell retry (`>=3:1` border, zero full-width banner); pure neutral graphite (`0.085`/`0.055`) `9px`/`7px` skeleton bars isomorphic at `1440`/`820` (`prefers-reduced-motion` static); fold secondary columns inline on every row at `<=860px`, clamp dirty titles to 2 lines, omit letter-monogram avatar circles beside full names.
- **`SM-15` Mobile Narrow & Touch**:
  - Reserve full-screen push for long forms/logs; omit fake drag handles unless swipe-to-dismiss is wired; enforce `>=44×44px` hard floor on all mobile rows, nav, close/back, and footer actions (wrap compact visual pills in `44px` tap targets with `>=3:1` inactive borders).
  - Use dual-ring `:focus-visible` on dark solid primary buttons (never dark ring on dark fill), `viewport-fit=cover` + `env(safe-area-inset-bottom)` on bottom bars/sheets, and zero horizontal overflow at `375`/`390px`.
