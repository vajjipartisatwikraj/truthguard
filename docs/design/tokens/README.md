Status: Built  
Last updated: 2026-12-06

# Design tokens

| What | Where |
|---|---|
| Token values (source of truth in code) | `frontend/src/styles/tokens.css`, CSS custom properties |
| The same values with their meaning | `DESIGN.md` at the repository root |
| Usage rules and reasoning | [`../foundations/`](../foundations/) |

Groups: surfaces, lines, text, actions, status (fg, background, border for five tones), dev flag, type (family, 7 sizes, weights, line heights, measure), space (4 px scale), shape (radii, border width), depth (one floating shadow), motion (3 durations, 1 easing), layout (bar, sidebar, content width, control heights, tap size), stacking.

Rule: component CSS may only use these variables for colour, size, duration and radius. Add a token first when one is missing. Known small exceptions: 1-2 px structural strokes (focus ring, spinner, step line), 10-12 px SVG text inside the graph, and the 2 px minimum bar width.
