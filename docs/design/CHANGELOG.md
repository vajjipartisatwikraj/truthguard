# Design documentation changelog

Newest first. One line per meaningful change.

## 2026-12-03
- Created the design documentation structure, templates and the first two decisions (UI stack, design workflow).
- Added the Impeccable skill to `.kiro/skills/impeccable/`.

## 2026-12-06
- Built the application UI: tokens, 40+ global and domain components, three role areas, sign-in, Dev Mode. Documents: `DESIGN.md`, `PRODUCT.md`, foundations (decided), components, screens, decisions 0003-0006, review.
- Fixed in review: horizontal overflow on phones (grid columns), sign-in return path, tables forcing width on phones, static pipeline diagram shown as "done".

## 2026-12-07
- Answer card shows the rule used (or the closest rule found) and the topic match; off-topic questions now end as Not covered with a reason naming the closest rule (decision 0007). Trust rules page has a Relevance check switch. Dev Mode retrieval step shows the relevance check.

## 2026-12-08
- Dev Mode pipeline is now a vertical node canvas: one frame per agent (Analyzer, Retriever, Synthesizer, Critic, Resolver, Output), its steps as nodes inside, arrows between them, dashed arrows for a revision. Updated components/pipeline-flow.md.
- Dev Mode canvas: the Critic's steps run left to right; clicking a node slides a details bar over the right of the workspace (replaces the Step details panel below the pipeline). Updated components/pipeline-flow.md.
- Dev Mode run page: Full screen button for the workflow workspace (controls, canvas and details bar). Updated components/pipeline-flow.md.
- Dev Mode canvas: the Resolver and Output steps also run left to right. Row nodes widened so long titles fit in two lines.
- Dev Mode: the Retriever is six steps (Keyword search, Meaning search, Merge and rerank, Relevance check, Scope check, Fetch every version). Each shows what happened, what it did and what it passes on. Updated components/pipeline-flow.md.
- Dev Mode canvas: a step that runs again (revision) is one node with Round 1 / Round 2 in the details bar, not a second copy. Updated components/pipeline-flow.md.
- Ask page: added an example question whose first draft is wrong and is corrected in round 2 (hotel expense cap, Finance staff at regional offices).
- Dev Mode: the Cross-check details show the conflicting pairs with the text of both passages and the NLI confidence, and the list of passages retrieved. Arrows that skip a frame go around it.
- Dev Mode: every step's details open with What happened / What it did / Passed on in plain words (including why a Route sent the draft back); the old data moved under Full record.

## 2026-12-22
- Dev Mode, Analyze step detail: three read-only rows added (policy question, facts the person states, how the question was read). They reuse the existing key-value list, so no new component, token or layout. Trust rules page: Directive added to the document types, with levels 0 to 9. Documents and Graph pages: Directive added to the type filters and labels.
- Answer card: a third clarification form asks for a missing fact (single-line text field plus Ask again). Reuses TextField, Button and the existing row layout.
## 2026-12-23
- Dev Mode redesign (decision 0009): replays open in a Story view (one entry per stage visit, in plain words; Diagram one click away); How it works shows each stage's question, Takes / Gives and who does the work (Code, Language model, Local model, Search index); a real sample run ships at /dev/sample; document deletion is traced. 'Who the rule applies to' sits in the Retriever stage. New components: RunStory, StageGuide, WorkTag (components/run-story.md). Review: reviews/2026-12-23-dev-mode-redesign.md.
