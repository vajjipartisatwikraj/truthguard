# Review: Dev Mode redesign (story view, stage guide, sample run)
Date: 2026-12-23  
Scope: `frontend/src/dev-mode/` (WorkflowsPage, WorkflowPage, PipelinesPage, RunStory, StageGuide, WorkTag, StepDetail)

## Checks run
- Impeccable mechanical detector over the changed files: no findings.
- TypeScript (`tsc --noEmit`): clean. Dev Mode unit tests: 23 passed (new: `story.test.ts`, 6 tests).
- Backend: the catalog test checks that every step the sample run recorded has a stage and a description, that "Who the rule applies to" is in the Retriever stage, and that the delete pipeline and the work legend are served.

## Critique (heuristic, by reading the screens)
- Clarity: a replay now says what each stage came to in a sentence; the loop back to the writer is named ("Back to Write a draft") instead of being a dashed curve to decode.
- Language model visibility: the WorkTag makes it visible that reading, matching and drafting use a model, and that the decision is code.
- Learnability: an empty install now has something to replay (the sample).
- Open: the Retriever stage holds seven steps and wraps onto a second row in the diagram. Accepted, as the owner asked for the step to sit there.

## Audit
- Keyboard: step rows are buttons, disclosures are native; focus rings use `--c-focus`.
- Motion: one authored moment (the pulse on the entry at work), off with reduced motion; scrolling follows only while playing.
- Responsive: single column; step rows stack under 40rem.
- Not yet done: a rendered screenshot pass at phone and desktop widths (`impeccable shot`) behind the demo sign-in.
