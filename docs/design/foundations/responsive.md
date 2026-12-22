Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Responsive behavior

## Decided
- Breakpoints (rem): 36 (phone), 40 (tables), 48 (pipeline goes vertical), 56 (sidebar becomes a drawer), 62 (secondary table columns hide).
- Phone: menu button opens a left drawer, role name moves into the drawer title, sign out is icon-only, dialogs and step details become bottom sheets, tables hide secondary columns, the pipeline replay stacks vertically.
- Touch targets are 44 px on coarse pointers.
- Checked in the rendered app at 390, 820 and 1280-1440 px (see `reviews/`).

## Rules
- No horizontal scroll on the page. Wide tables scroll inside their own region.
