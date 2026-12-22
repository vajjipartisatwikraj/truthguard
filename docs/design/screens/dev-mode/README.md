Status: Built (removable, see decision 0004)  
Last updated: 2026-12-06

# Dev Mode screens (read-only)

Reached from the "Dev Mode" button in the navbar (any role, builds with `VITE_DEV_MODE=1`, API with `DEV_MODE=1`). A dark banner states that it is read-only.

| Screen | Route | Contents |
|---|---|---|
| Workflows | `/dev` | Recent workflows by kind (question, document, escalation, trust rules) with status, step count, time |
| Workflow | `/dev/workflows/:id` | Animated replay (play, pause, next step, restart, skip, speed), the step you pick with its detail, run summary |
| Knowledge graph | `/dev/graph` | Own-layout graph of documents and links, type filters, finder, zoom and drag, legend, details and neighbours |
| How it works | `/dev/pipelines` | The four pipelines as designed, what each step does and which function runs it, the six components |
