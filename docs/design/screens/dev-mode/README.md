Status: Built (removable, see decision 0004)  
Last updated: 2026-12-23
# Dev Mode screens (read-only)
Reached from the "Dev Mode" button in the navbar (any role, builds with `VITE_DEV_MODE=1`, API with `DEV_MODE=1`). A dark banner states that it is read-only.

| Screen | Route | Contents |
|---|---|---|
| Workflows | `/dev` | Recent workflows by kind (question, document, deletion, escalation, trust rules). A question shows its answer status and value. Link to the sample run |
| Workflow | `/dev/workflows/:id` | Result line (status, value, steps, time, parts, rewrites). Replay controls. **Story** view (default): one entry per stage visit with plain sentences, steps and full records one click away. **Diagram** view: the canvas of stages and steps. Run details |
| Sample run | `/dev/sample` | The same replay on a real recorded question shipped with Dev Mode (decision 0009) |
| How it works | `/dev/pipelines` | Tabs for the five pipelines. **Stages** view: each stage's question, Takes / Gives, who does the work, its steps and functions. **Diagram** view. Who-does-the-work legend. For questions: the sample run, stage by stage. Components and where they live |
| Knowledge graph | `/dev/graph` | Own-layout graph of documents and links, type filters, finder, zoom and drag, legend, details and neighbours |

## The question pipeline, as shown
1. **Read the question**: policy question, facts about the person, as-of date, parts (code + language model).
2. **Find the rule**: keyword and meaning search, rerank, relevance check, who the rule applies to, scope check, every version.
3. **Write a draft**: answer and claims with citations (language model).
4. **Check the draft**: citations, passages compared, one fact per claim, each claim tested, date and scope, verdict (code + NLI).
5. **Decide**: the trust rules; a draft that disagrees goes back (code only).
6. **Deliver**: final checks (numbers in a source, the person's numbers computed) and the passport (code).
