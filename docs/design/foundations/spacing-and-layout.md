Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Spacing and layout

## Decided
- 4 px scale: `--s-1` (4) to `--s-16` (64).
- App shell: 56 px top bar, 232 px sidebar (from 896 px up), content max 1216 px, 32 px padding (16 px on phones).
- Pages are stacks of **panels** on the canvas. A panel is never nested inside a panel; inner groups use a tinted fill.
- `FigureStrip` shows key numbers in one bordered strip instead of separate big-number cards.
- Two-column regions use `grid-template-columns: repeat(auto-fit, minmax(min(100%, 24rem), 1fr))`.
- Grid children use `minmax(0, 1fr)` so wide tables scroll inside their panel instead of widening the page.

## Rules
- More space above a heading than below it. Groups are tight, sections are separated.
