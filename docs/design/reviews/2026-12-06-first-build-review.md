# Review: first build of the application UI

Date: 2026-12-06  
Scope: all screens (end user, admin, auditor, Dev Mode)  
Method: **self-review by the agent that built it.** The Impeccable launcher (`impeccable context`) did not run in this environment, so `critique`, `audit`, the design detector and the finish reviewer sub-agent were **not** run. Rendered screens were captured with headless Edge (desktop 1280-1440 px, tablet 820 px, phone 390 px through the DevTools protocol, since headless Edge refuses a window narrower than about 500 px) and read by eye.

## What was checked
- Every role's start page and the main screens at desktop; answer, admin overview, documents, dev workflow and graph at phone and tablet.
- Behaviour covered by tests: 18 frontend tests (components, keyboard, focus return, format helpers, sign-in link safety, graph layout) and 24 backend tests (roles, CSRF header, cookie flags, escalation flow, trust versions, upload validation, ingestion, Dev Mode read-only, Dev Mode isolation).

## Found and fixed
| Finding | Fix |
|---|---|
| Wide comparison table pushed the whole answer wider than a phone (grid column sized to content) | Grid columns use `minmax(0, 1fr)`; table `min-width` only above 40 rem |
| Direct sign-in link sometimes landed on the home page instead of the requested path (stale "signed out" check overwrote the new session; login page ignored the return path) | Cancel stale session query on sign-in; sign-in page honours the return path |
| Answer repeated its reason twice and showed `[S1]` markers | Markers stripped for display; reason shown once |
| "None of the sources could be used" shown for unresolved answers | Removed (sources exist, they conflict) |
| Static "How it works" diagram looked like a finished run (green checks) | New neutral `idle` step state |
| Bars showed a dot for a zero value | Removed minimum width |
| Dev Mode button wrapped onto two lines on phones; role icon with no text | `nowrap`; role moved into the drawer title |
| Graph canvas left a large empty area on phones; groups packed in a narrow column | Canvas height follows the picture; groups packed to the screen's shape |
| Passport summary squeezed into two columns | One column |

## Open
- No screen-reader pass and no automated accessibility run. Contrast reasoned from tokens, not measured.
- Only light theme. Not checked: very long document titles, right-to-left text, browsers other than Edge/Chromium.
- Graph nodes without links are not keyboard focusable (they are reachable through the document finder).
- The graph shows 190 documents with no link by choice (hidden by default).
- The visual direction was not chosen through Impeccable's decision page. If the project owner wants one, run it and compare with `DESIGN.md`.
- Run `impeccable critique` and `impeccable audit` once the launcher works, and add the results here.
