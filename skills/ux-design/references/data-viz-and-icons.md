# Data Visualization & Linear Icon Discipline

> **Load when**: designing or polishing dashboards, charts, KPI panels, or UI icon systems.
> **Do NOT load when**: writing non-visual state logic or pure prose/chat flows without charts.

## 1. Zero-Emoji Linear Icon System
- **Zero decorative emojis**: strip `👋 ✨ 🔥 🚀 💰 ⚠️ ✅ ⏳` from navigation, headings, KPI cards, tooltips, legend items, and status buttons (only allow emojis inside user chat content or an explicit emoji picker).
- **Single linear set & stroke weight**: stick to one linear icon family (`lucide-react`, `@phosphor-icons/react` regular, or `@tabler/icons-react`) at uniform `strokeWidth={1.5}` (or `1.75`).
- **Optical pairing**: `14px` beside small badges/labels, `16px` beside body/buttons, `18–20px` for topbar tools. Default icons to muted neutral ink (`>=3.0:1` UI contrast), applying accent ink only on active/selected states.
- **Dots over icons in legends**: replace decorative icons next to chart series (`Revenue`, `Cost`) with `6–8px` solid circles matching each series hue.
- **Compact card actions**: use `32px` subtle icon buttons (`44px` hit target on mobile) instead of full-width gradient report buttons.

## 2. Chart Craft Recipes (Bar / Line-Area / Heatmap)
Always render real axis ticks, scales, and units (`tabular-nums`); ban 3D depth, heavy grid boxes, and unscaled sparklines.
- **Bar / Stacked Bar**:
  - Use structured segments: solid primary fill for actuals, low-alpha secondary fill for mid tiers, and a crisp `45°` SVG hatch `<pattern id="diagHatch">` for target/capacity overlays.
  - Keep bar radii tight (`4–6px`) with consistent inter-bar gaps (`10–15%` of bar width) and faint horizontal guides (`<=6%` opacity) at most.
  ```svg
  <defs>
    <pattern id="diagHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <line x1="0" y1="0" x2="0" y2="8" stroke="currentColor" stroke-width="2" stroke-opacity="0.32" />
    </pattern>
  </defs>
  ```
- **Line / Area**:
  - Smooth monotone curve (`1.5–2px` stroke) with subtle top-to-bottom area wash (`12–18%` down to `0%` opacity).
  - Hide persistent point markers; show 1 stroked active dot + a `1px` vertical crosshair on hover/focus.
  - Keep floating tooltips elevated with compact radius (`6–8px`), showing muted date + series dot + bold `tabular-nums` value (zero emojis or `!`).
- **Heatmap / Activity Matrix**:
  - Use 4–5 opacity/lightness stops of one accent (`12% / 30% / 55% / 85% / 100%`) instead of rainbow clashing hues; soften zero/low cells with neutral surface or `45°` hatch.
  - Use `4–6px` cell radius, `4–6px` uniform gaps, and quiet abbreviated axis labels.

## 3. Accessibility & Motion Floor
- Maintain `>=4.5:1` contrast on chart labels/values and `>=3.0:1` on graphic elements (`color-and-type.md` §1); honor `prefers-reduced-motion` by disabling chart entrance sweeps.
