Status: Built  
Last updated: 2026-12-06

# Components: feedback

| Component | Use |
|---|---|
| `Alert` (info, ok, warn, danger) | A message that stays on the page, with an optional action. `danger` has `role="alert"`. |
| `Spinner`, `LoadingBlock` | Loading with a text label ("Loading the answer…"). |
| `Skeleton` | Placeholder lines while content of known shape loads. Pulses opacity (no gradient sweep). |
| `EmptyState` | No data yet. Says what will appear and offers the next action. |
| `ErrorState` | A failed load with the server's message and a "Try again" button. |
| `Toast` (`useToast`) | A short confirmation that disappears after 4.5 s. Announced politely. Never carries the only copy of important information. |

Rules: errors name the problem and the recovery; empty states are never blank.

Tokens: status colour sets (`--c-ok*`, `--c-warn*`, `--c-danger*`), `--sh-float`, `--z-toast`.  
Code: `frontend/src/ui/Feedback.tsx`.
