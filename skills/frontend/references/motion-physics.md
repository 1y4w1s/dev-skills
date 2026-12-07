# Motion Physics & Interaction Polish

> **Load when**: writing CSS/JS transitions, popovers, drawers, tooltips, button press feedback, drag gestures, or reduced-motion rules.
> **Do NOT load when**: writing static text layout or pure data-fetching logic.

## 1. Frequency-Based Motion Budget
- **100+ times/day** (command palette, keyboard list navigation, inline cell edit): **`0ms` instant—no animation ever**.
- **Tens of times/day** (tab switch, filter toggle, inline dropdown): minimal (`<= 150ms`) or instant.
- **Occasional** (modals, drawers, toasts, popovers): standard (`<= 300ms` UI controls; `<= 500ms` drawers/modals; ~`400ms` toasts).
- **Rare / first-time** (onboarding completion, milestone): deliberate delight, still skippable and reduced-motion safe.

## 2. Concrete CSS/JS Motion Rules
- **Compositor-only properties**: animate `transform` and `opacity` (and subtle `filter: blur(2px)` `< 20px` for crossfades); never animate `width`, `height`, `top`, `left`, `margin`, or `padding` (triggers layout reflow).
- **Never `transition: all` / `transition-all`**: explicitly list properties (`transition: transform 150ms cubic-bezier(0.23, 1, 0.32, 1), opacity 150ms ease-out`).
- **Never animate from `scale(0)`**: real objects do not materialize from zero volume; enter from `scale(0.95); opacity: 0` (popovers use `transform-origin` anchored to trigger; centered modals use `center`).
- **Never use `ease-in` on enter**: `ease-in` feels sluggish on response; use custom `ease-out` (e.g., `cubic-bezier(0.23, 1, 0.32, 1)`), and make exits slightly faster than entrances.
- **Interruptibility**: prefer CSS `transition` or velocity-preserving springs over non-interruptible `@keyframes` for stateful toggles.
- **Tactile press & hover gating**: button `:active` subtle `transform: scale(0.97)` (`100–160ms`); wrap hover-only states in `@media (hover: hover) and (pointer: fine)` to prevent sticky hover on touch devices.
- **Tooltips & drag gestures**: after the first tooltip opens, adjacent tooltips open at `0ms` instant; during drag, mutate `element.style.transform` directly (never parent CSS variables), use pointer capture, boundary damping, and velocity dismissal (`|distance| / elapsedTime > 0.11`).
- **Reduced motion**: under `@media (prefers-reduced-motion: reduce)`, disable spatial translation/scale and fall back to instant or short (`<= 200ms`) color/opacity crossfades.
- **Tap highlight**: set `-webkit-tap-highlight-color: transparent` on touch controls only when a clear `:focus-visible` ring and `:active` scale feedback are present.
- **Asymmetric button press**: press (`:active:not(:disabled):not([aria-disabled="true"])`) drops in `50–80ms` to `scale(0.96–0.97)` and releases over `180–240ms` (`cubic-bezier(0.23, 1, 0.32, 1)`); declare the `200ms` release transition on every interactive base selector (`.btn`, `.tab-btn`, `.row-btn`, `.filter-btn`) so release never snaps at `0ms`, and never combine `translateY(1px)` with `scale()` or blanket-exclude `[aria-haspopup]`.
- **Rim highlights & focus gap**: pair primary/secondary button surfaces with subtle `inset 0 1px 0` (`0.12–0.18` alpha) rim highlights and give `:focus-visible` a `2px` `--bg` breathing gap (`box-shadow: 0 0 0 2px var(--bg), 0 0 0 4px var(--ring)`) so focus rings never blend into `--accent` buttons.
- **Micro-controls**: Switch thumbs stretch slightly on `:active` before gliding; SegmentedControl options compress (`scale(0.96)`) on press; Choice rows highlight their nested Switch/Checkbox on row hover.
- **Context over dogma**: apply tactile rims and press physics proportionally to interactive controls—keep flat editorial links and `100+/day` high-frequency rows clean and `0ms` instant.
