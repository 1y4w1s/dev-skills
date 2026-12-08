# Art Direction, Visual Ceiling-Raiser & Screenshot Iteration

> **Load when**: designing a flagship landing page, workspace, portfolio, or redesign where high visual taste, brand character, and breaking generic AI-template sameness matter.
> **Do NOT load when**: fixing a minor alignment, copy, or CSS bug inside an existing settled design system.

## 1. Break the "Safe Neutral Template" Trap (Aesthetic Direction Card)
Negative guardrails (`anti-slop.md`) raise the floor from 40 to ~78, but cannot raise the ceiling alone. Before writing code on a flagship surface, lock a **4-line Aesthetic Direction Card**:
1. **Visual Reference Anchor**: Ground the aesthetic in 1–2 real visual references (user-provided screenshot/site, or 2 contrasting directions proposed upfront — e.g., warm editorial print vs. tactile hardware instrument vs. crisp Swiss grid).
2. **Color Temperature & Signature Accent**: Choose a deliberate surface temperature (warm paper/stone, deep ink/obsidian, or tinted neutral) and **one high-conviction signature accent** — reserve neutral graphite strictly for unbranded internal admin tools, never as a blanket default.
3. **Typography Voice & Scale Tension**: Pair a distinctive display voice (editorial serif, sharp grotesk, or technical mono, honoring CJK pairing rules) with unmistakable Hero-to-body scale contrast (`>= 2.2x` on `Persuade`/`Experience`/`Read`).
4. **Hero Visual Centerpiece**: Name the ONE concrete artifact that carries the viewport (real product UI specimen, interactive canvas, data visualization, or authentic photography — never bare text stacked over generic cards).

## 2. Composition Rhythm & Anti-Sameness
- **Vary section cadence**: alternate asymmetric splits, full-bleed specimens, hairline index tables, and quiet typographic breaks instead of repeating uniform 3-column icon cards.
- **Macro/micro spacing tension**: pair generous outer breathing room (`64–120px` section rhythm on `Persuade`/`Experience`) with tight internal grouping (`6–12px`) rather than uniform `24px` padding everywhere.
- **Living atmosphere (Tier 3 flagship)**: on `Experience`/`Persuade` hero stages, avoid cramping the hero under a 3-dot fake macOS window; give the hero `100svh` breathing room with a living `<canvas>` wave field (frozen under `prefers-reduced-motion`), subtle SVG film grain, and pointer-tracking `.spotlight-surface`.
- **Streaming proof over static blocks**: stream reasoning steps and output transitions live rather than snapping static text blocks on tab switch.
- **One genuine interactive centerpiece**: every Tier 3 page must ship one working interactive mechanism (live streaming theater, physical instrument/audio dial, polarity/proportion composer, or keyboard-driven console)—never 3 static icon cards.
- **Earn every container**: remove redundant card borders and boxes when alignment, typography scale, and whitespace already separate groups cleanly.

## 3. Mandatory Screenshot Critique Loop (78 -> 92+ Ceiling Raiser)
- **Never ship a flagship UI from one-shot blind code generation**: models cannot judge visual balance, cropping, or emotional tone from raw HTML/CSS alone.
- **Inspect real pixels + computed styles**: capture rendered screenshots at `1440×900` and `820×900` (plus `390×844` if mobile), cross-check visual judgment with `getComputedStyle`, DOM bounding rects, and RGB pixel sampling (never rely on thumbnail eyeballs alone for hairline borders or background seams), list the **top 3 visual defects**, and execute **>= 1 targeted visual polish pass** before handoff.
- **Honest fallback**: if no browser/screenshot tool is available in the current session, explicitly report `NOT_VERIFIED_VISUALLY` and ask the owner for a screenshot pass rather than claiming high-craft visual completion.

## 4. Hero-First Cold Gate (Tier 1R & Tier 3)
- Applies to both **Tier 3** greenfield and **Tier 1R** brownfield reshapes (never token-tune when structural reshape is ordered, and never escape to an isolated `/showcase` island route).
- For **Tier 3** (`Persuade` / `Experience` greenfield or full redesign), do **not** generate all 6-8 sections blindly in one pass.
- Build `:root` tokens + the Hero section (`1280x800` + `375px`) first, run `ui_runtime_probe.py <html_file> --require-runtime --screenshot <tmp_dir>` and inspect `desktop_1440x900.png` + `mobile_375x812.png`, fix hierarchy/contrast/whitespace defects, and only then expand the remaining sections.
