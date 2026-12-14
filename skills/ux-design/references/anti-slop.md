# Anti-AI-Slop & Real Visual Asset Discipline

> **Load when**: designing or auditing landing pages, enterprise sites, dashboards, or card grids to strip AI-generated visual clichés.
> **Do NOT load when**: writing non-visual state logic or backend code.

## 0. Top-Priority Desktop & Workbench Restraint (Read First)
- **Quiet surfaces, no stage spotlights**: avoid `radial-gradient` spotlights, heavy floating shadows, serif display mashups, and asymmetric chat-bubble tails; separate surfaces via `2–4%` luminance steps and `1px` hairlines.
- **Compact `Operate` density**: keep headers `16–18px`, panel radii crisp (`6–8px`), primary actions neutral graphite, and edit canonical CSS/tokens directly without stacking override stylesheets.

## 1. High-Frequency AI-Slop Tells to Eliminate
- **Eyebrow & numbering clutter**: remove decorative `01 //`, `FEATURED`, or uppercase pill kickers above every heading unless they carry real taxonomy.
- **Subtitle & botsplaining reflex**: cut redundant 2-line filler paragraphs that merely restate the heading, and never leak internal design notes (`"Clean modern card layout"`) into copy.
- **Fake status & pulsing dots**: never put `animate-pulse` on static `"System Operational"` / `"Live"` badges; reserve pulse exclusively for genuine `aria-busy` loading skeletons.
- **Stateless decoration**: remove decorative emojis in headings, tinted square icon boxes repeated identically across 3 equal cards, thick colored left-border stripes without semantic state, and hue-to-hue neon gradients (`from-purple-500 to-cyan-400`) or gradient text on body headings.
- **Micro-restraint for dark & editorial tools**:
  - Never pair thick `border-l-4` accent stripes with large rounded corners (`rounded-lg+`)—prefer subtle `1px` borders or flat inner pills.
  - Eliminate stacked input borders (outer box + inner box + internal divider + top hairline) on floating composers.
  - Omit redundant page titles when the top masthead already displays the active route/page name.
  - Use a soft `mask-image` bottom fade on borderless long-scroll regions instead of hard bottom dividers.
- **Equal 3-stat card reflex**: if one metric matters most, make it visually primary and demote secondary context instead of forcing 3 identical KPI boxes.
- **Chartjunk**: drop 3D effects, heavy gridlines, redundant legends, and decorative sparklines with no scale or unit.
- **Generic AI-admin skin**: on dense `Operate` tools, avoid the boilerplate `28px` dashboard H1 + filler subtitle + `12px` puffy white cards + unrequested forest-green/indigo accent; keep headers compact (`16–18px`), panel radii sharp (`6–8px`), and default unbranded primary actions to neutral graphite.
- **Off-scale magic spacing**: snap layout spacing (`padding`/`margin`/`gap`) to the 4px scale (`4/8/12/16/20/24/32/40/48/64`); optical tokens (font size, radius, border, control height, breakpoints) follow `color-and-type.md` §3.
- **No self-test metrics as UI copy**: never print `0.000 CLS`, `WCAG AA VERIFIED`, or `NO SHADOWS` inside product footers or status bars—use real domain telemetry (`epoch`, `lease_ttl`, `region`).
- **No fake UI props or dead shortcuts**: never render a `Cmd+K` pill without wiring `Meta+K`/`Ctrl+K` + `Esc` focus restoration, never render a search bar over a 3-row static table just to mimic a dashboard, and keep styling in semantic CSS classes rather than scattered inline `style="..."` attributes.
- **Copy-to-runtime parity**: never claim control counts, effects, or modes in UI copy or spec tables that are not actually wired in the interactive centerpiece, and ensure preset/mode cards that depict distinct modes (waveforms, algorithms, themes) mutate the real underlying model parameters rather than only labels.
- **No redundant spec repetition**: keep one authoritative spec/data ledger rather than repeating the same metrics across hero facts, narrative rows, spec tables, and pricing lists.
- **Never fake 3D modeling with raw SDF math blobs**: never use procedural Shadertoy primitives (`smin(torus, octahedron)`) as a centerpiece 3D object; reserve raw GLSL strictly for 2D atmospheric light fields/grain, and require real exported `.glb`, Spline scenes, or photography whenever an actual 3D object is needed.

## 2. Real Visual Assets (Eliminating Plastic Feel)
No typography or CSS polish can rescue a corporate or marketing page built on empty gradient boxes:
- **Prefer real evidence**: actual cropped product UI screenshots, real photography with natural lighting and consistent aspect ratio (`object-fit: cover`), or clean schematic diagrams.
- **Asset hygiene**: every `<img>` must declare `alt` (`alt=""` for purely decorative images), preserve intrinsic aspect ratio (no stretched/squashed photos), and never ship broken URLs (`naturalWidth === 0`).
- **When real photos are unavailable**: use authentic UI previews, structured data tables, or typographic editorial layouts rather than synthetic purple-glow blobs or fabricated portraits.

## 3. EN/ZH Copy Purification & Numeric Discipline
When refining AI-drafted interfaces, run a brief structural audit (list 3–8 concrete defects first, check monotonic spacing `outer >= section >= card >= tight stack`, and enforce equal-width sibling tracks) alongside these copy rules:
- **Ban AI-slop filler & shouting**: remove `AI-powered` / `AI-generated` / `holistic` / `synergy` / `supercharge` / `seamless workflow` / `全链路赋能` / `一站式智能` / `实时协同核心指标`, strip celebratory `Welcome Back!!` greetings and all `!`/`!!` punctuation, and reserve `UPPERCASE` strictly for tiny muted headers (`11–12px`).
- **Replace vague labels with real domain nouns & numbers**:
  | Surface | AI-Drafted Clutter | Purified Production Copy |
  |---|---|---|
  | Greeting | `👋 Welcome Back, Arthur!! ✨` / `赋能您的一站式洞察` | `Morning, Arthur` / `本周工作台` |
  | Module Header | `REVENUE PERFORMANCE OVERVIEW` / `✨ 智能营收表现全览` | `Revenue` / `营收趋势` |
  | Legend Scale | `Low · Mid · High · Peak 🔥` | `500+ · 1,000+ · 2,000+ · 3,000+` |
  | Status Badge | `Done ✅` / `Wait ⏳` | `Achieved` / `On-Process` (`已达成` / `进行中`) |
  | Primary Action | `🚀 View Full AI Report` | `Export` / `导出报表` |
- **Numeric hierarchy**: apply `tabular-nums` (`color-and-type.md` §2), dim/downsize currency signs (`$`, `¥`) beside bold KPI figures, and keep percentage decimals uniform across sibling cells (`+12.4%`).
