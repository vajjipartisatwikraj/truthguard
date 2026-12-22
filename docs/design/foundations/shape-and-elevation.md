Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Shape and elevation

## Decided
- Radius: 4 (tags, focus), 6 (controls), 8 (panels, dialogs), full (badges, switches, step markers).
- 1 px hairline borders separate regions. Flat by default.
- Only floating layers cast a shadow: toast, dialog, drawer, graph search results (`--sh-float`, with offset and blur).
- Stacking tokens: sticky 20, nav 30, overlay 50, toast 60.

## Rules
- No hard offset shadows, no zero-offset glow, no one-sided accent bars on boxes.
