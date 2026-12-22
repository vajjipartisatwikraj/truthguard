Status: Built  
Last updated: 2026-12-06

# Components: layout and data display

| Component | Notes |
|---|---|
| `PageHeader` | `h1`, optional description and actions. No kicker above the title. |
| `Panel` | Bordered white region with an optional heading row. Never nested. `flush` removes padding for tables and lists. |
| `Stack` | Vertical rhythm using spacing tokens. |
| `FigureStrip` | Key numbers in one bordered strip (label, value, optional note). Replaces separate big-number cards. |
| `KeyValue` | Label and value rows, one or two columns, stacks on phones. |
| `Tag`, `Badge` | Small labels. `Badge` adds tone and an optional icon. |
| `Tabs`, `TabPanel` | Arrow keys, Home, End. Selected tab has a 2 px ink underline. |
| `Table` | Caption (screen readers), column definitions, `hideBelow` for secondary columns, optional row click and Enter key. Scrolls inside its region. |
| `Pagination` | "21-40 of 120" with previous and next icon buttons. |
| `CodeBlock` | Monospace block with a Copy button. Focusable so it can scroll by keyboard. |
| `Timeline` | Vertical list of events (trust rule history). |
| `BarList` | Horizontal bars with the number written beside each bar. |
| `Disclosure` | Native `<details>` with a rotating chevron. |

Tokens: spacing, border, surface tokens only.  
Code: `frontend/src/ui/Layout.tsx`.
