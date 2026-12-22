Status: Built  
Last updated: 2026-12-06

# Component: StatusBadge and Badge

## Purpose
Shows the outcome of an answer or rule. The single place where the five statuses get their colour, icon and word.

| Status | Word | Icon | Tone |
|---|---|---|---|
| CONSISTENT | Consistent | circle-check | green |
| CONFLICT_RESOLVED | Conflict resolved | merge | teal |
| UNRESOLVED | Unresolved | alert | red |
| NEEDS_CLARIFICATION | Needs clarification | help | amber |
| NOT_COVERED | Not covered | circle-slash | grey |

`Badge` is the same shape for other states (escalation, upload, document approval). Sizes `md` (28 px) and `sm` (22 px).

## Accessibility
The word is always visible text. The icon is decorative. Colour pairs are tested for text contrast in tokens.

## Code
`frontend/src/ui/StatusBadge.tsx` (`STATUS_META` also supplies the one-line meanings). Test: `ui/ui.test.tsx`.
