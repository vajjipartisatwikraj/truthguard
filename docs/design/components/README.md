# Components

Every component is written for this project (no UI library). Global components live in `frontend/src/ui`, import from `@/ui`. Domain components live in `frontend/src/domain`. Dev Mode components live in `frontend/src/dev-mode` and are not part of the product.

Each document follows `templates/component.md` (purpose, variants, states, behaviour, responsive, accessibility, tokens, code, review log), condensed per family.

| Document | Components | Code |
|---|---|---|
| [button.md](button.md) | Button, LinkButton, IconButton | `ui/Button.tsx` |
| [form.md](form.md) | Field, TextField, TextArea, Select, Checkbox, Switch, SegmentedControl, FileDrop | `ui/Form.tsx` |
| [feedback.md](feedback.md) | Alert, Spinner, Skeleton, LoadingBlock, EmptyState, ErrorState, Toast | `ui/Feedback.tsx` |
| [overlay.md](overlay.md) | Dialog, Drawer | `ui/Overlay.tsx` |
| [layout-and-data.md](layout-and-data.md) | PageHeader, Panel, Stack, FigureStrip, KeyValue, Tag, Tabs, Table, Pagination, CodeBlock, Timeline, BarList, Disclosure | `ui/Layout.tsx` |
| [status-badge.md](status-badge.md) | StatusBadge, Badge | `ui/StatusBadge.tsx` |
| [domain-components.md](domain-components.md) | AnswerCard, SourceCitation, ConflictComparison, EscalationCard, PassportViewer | `domain/` |
| [pipeline-flow.md](pipeline-flow.md) | PipelineFlow, useReplay, StepDetail (Dev Mode) | `dev-mode/` |
| [run-story.md](run-story.md) | RunStory, StageGuide, WorkTag (Dev Mode) | `dev-mode/` |

Rules for every component: tokens only, a visible focus state, a disabled and a loading state where relevant, keyboard operable, no nested bordered panels.
