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
