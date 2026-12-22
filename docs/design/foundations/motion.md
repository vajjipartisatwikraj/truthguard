Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Motion

## Decided
- Durations 120, 200, 320 ms (`--dur-1..3`), exponential ease-out (`--ease-out`).
- Used for: hover and focus colour, toggles, drawer and dialog entry, toast entry, disclosure arrows.
- The one authored animation is the **pipeline replay** in Dev Mode: each step runs (spinner arc), the line to the next step fills, the marker settles to its recorded status. Replay length follows the real step duration (bounded 0.55-1.8 s) and the speed control (0.5x, 1x, 2x).

## Rules
- `prefers-reduced-motion` sets all durations to 1 ms and the replay moves through steps without waiting.
- Content is visible without animation; no motion hides information.
