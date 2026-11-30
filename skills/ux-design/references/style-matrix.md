# Adaptive Style Matrix & Design Dials

> **Load when**: recommending or choosing a visual style, palette temperature, typography voice, and density for a **new** UI or redesign (`ux-design`), before locking the 4-line Aesthetic Direction Card (`art-direction-and-iteration.md`).
> **Do NOT load when**: adding a page/component inside an **existing settled design system** (inherit existing tokens and skip this file) or auditing only for accessibility/spacing bugs (`anti-slop.md`, `color-and-type.md`).

## 1. Surface Mode × Business Kind Gate
First lock **one Surface Mode** (`surface-modes.md`) and **one Business Kind**, choosing only from the 6 §2 archetypes below:

| Business Kind | Typical Surfaces | Allowed Styles (§2 Archetypes) | Explicitly Blocked (Never Use) |
|---|---|---|---|
| `software` / `tech` | SaaS, DevTools, AI console, Admin | `Swiss Precision Grid`, `Tactile Hardware`, `Obsidian Telemetry`, `Warm Paper Editorial` | Fake 3D hero blobs, neon purple-cyan gradients, ungrounded `01 //` kickers |
| `product` | Hardware, E-commerce, Physical brand | `Tactile Hardware`, `Warm Paper Editorial`, `Quiet Minimal Lookbook` | Dark-mode SaaS bento cards, synthetic render mockups over real photos |
| `service` / `place` | Studio, Cafe, Clinic, Hotel, Agency | `Warm Paper Editorial`, `Quiet Minimal Lookbook` | Shader backgrounds, dark terminal heroes, dashboard KPI card grids |
| `gaming` / `media` | Game, Interactive showcase, Magazine | `Obsidian Telemetry`, `Brutalist Poster`, `Warm Paper Editorial` | Generic white 12px-radius SaaS cards, unbranded graphite admin chrome |

## 2. Curated Style Matrix (`Best For` vs `Do Not Use For`)

| Style Archetype | Surface Mode | Best For | Do Not Use For | Illustrative Palette & Type Direction | Complexity |
|---|---|---|---|---|---|
| **Swiss Precision Grid** | `Operate` / `Read` | Ops consoles, ERP, data tables, docs | Emotional brand launches | Crisp neutral (e.g. `#FAFAFA`/`#111`), 1 sharp accent, Grotesk + Mono `tabular-nums` | Low |
| **Warm Paper Editorial** | `Persuade` / `Read` | Essays, portfolios, service studios, B2B trust | High-frequency trading/ops | Warm stone (e.g. `#F6F4EF` + `#1C1917`), Serif display + clean Sans | Medium |
| **Tactile Hardware** | `Persuade` / `Operate` | Audio/dev tools, hardware, local desktop apps | Legal/compliance portals | Matte slate/zinc surfaces, hairline 1px borders, physical keycap contrast | Medium |
| **Obsidian Telemetry** | `Operate` / `Experience` | Monitoring, security, gaming, night-shift tools | Daytime retail, cafes, forms | Deep obsidian (e.g. `#0B0D12`, never pure `#000`), muted slate borders, crisp data | Medium |
| **Brutalist Poster** | `Persuade` / `Experience` | Events, creative releases, indie tools | Enterprise ERP, dense forms | High-contrast ink/paper, oversized display scale (`>= 3x`), zero soft shadows | Low |
| **Quiet Minimal Lookbook** | `Persuade` | Consumer products, architecture, hospitality | Multi-pane SaaS workspaces | 85%+ neutral canvas, real full-bleed photography, restrained 1-line captions | Low |

## 3. Three Design Dials (Qualitative Guides)
Record three explicit dial choices (`Low / Mid / High` or `1–10`) beside the Aesthetic Direction Card:
- **Variance**: `Low (1–3)` = strict symmetric grid (`Operate` tables/forms); `Mid (4–6)` = structured split + varied section cadence; `High (7–10)` = editorial asymmetry (`Persuade`/`Experience` only).
- **Motion**: `Low (1–2)` = `0ms` instant state (`100+/day` actions); `Mid (3–5)` = crisp `<= 150ms` `ease-out` micro-feedback (aligned with `motion-physics.md`); `High (6–8)` = choreographed reveal (`Persuade` only, zero `scale(0)` or reflow).
- **Density**: `Low (1–3)` = airy (`24–96px` section rhythm, `Persuade`); `Mid (4–6)` = balanced (`12–24px`, `Read`/SaaS); `High (7–10)` = compact (`4–12px` internal gaps, `32/38px` controls, `Operate`).

## 4. Two-Pass Token Pre-Check (Before Writing New-System UI Code)
1. **Draft Token Plan**: output 4–6 hex/OKLCH tokens (`bg`, `surface`, `ink`, `muted`, `accent`, `border`), font pairing (explicit CJK fallback), 3 dial choices, and a 5-line ASCII layout wireframe.
2. **Self-Critique Against `anti-slop.md`**: verify zero unrequested forest-green/indigo defaults, zero decorative `01 //` or uppercase kickers, and `>= 4.5:1` body contrast before writing CSS/HTML.
