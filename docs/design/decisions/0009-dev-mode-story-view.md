# 0009: Dev Mode opens a run as a story, and ships a sample run
Status: Accepted  
Date: 2026-12-23  
Decided by: project owner (request: "make it simpler to understand, with a sample workflow")

## Context
The pipeline grew: the question is read by a language model, the applicability step matches the person to a rule version, the Critic has six checks, the Resolver can send the draft back, and a question can have several parts. A replay was a canvas of up to 20 boxes per part. It showed everything but told the reader little: what came out of each stage had to be read step by step in the details bar. An empty install had nothing to replay.

## Decision
- A replay opens in a **Story** view: one entry per visit to a stage, with plain sentences built from the recorded detail. The canvas stays one click away as the **Diagram** view.
- Every step in the catalog says **who does the work** (Code, Language model, Local model, Search index), so the reader can see that the decision itself is code.
- The Retriever stage holds "Who the rule applies to", the scope check and fetching the versions, as the owner asked. It wraps onto a second row of the diagram.
- A **sample run** (a real recorded question with one rewrite) ships in `truthguard/devtools/sample_run.json`, served read-only at `/api/dev/sample` and replayed at `/dev/sample`.
- Deleting a document is traced as its own workflow kind.

## Alternatives considered
- Simplify the canvas (fewer nodes): loses the per-step evidence the diagram exists for.
- A separate "stage" node per stage on the canvas: still a diagram to decode, and poor on phones.
- A sample made up by hand: drifts from what the pipeline really records; a recorded run is checked by a test against the catalog.

## Consequences
- Story sentences depend on the shape of each step's recorded detail; `story.ts` falls back to the step's own `happened` text, so an unknown step still reads.
- The sample is a snapshot. It refers to documents in the test corpus, which may not be in every library.
