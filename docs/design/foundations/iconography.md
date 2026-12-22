Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Iconography

## Decided
- One icon set drawn in `frontend/src/ui/Icon.tsx`: 24 px grid, 1.75 stroke, round caps and joins, plain SVG paths. No icon font, no emoji, no Unicode glyphs as icons.
- Sizes 14 (inside badges), 16 (small buttons), 18 (default), 20-24 (empty states).
- The logo mark (two sheets, the front one ticked) is drawn in `layout/Brand.tsx` and `public/favicon.svg`.

## Rules
- Icon-only buttons need a `label` (accessible name and tooltip).
- An icon never sits above a heading as decoration.
