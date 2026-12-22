Status: Built (Dev Mode only)  
Last updated: 2026-12-08

# Component: PipelineFlow, useReplay, StepDetail

## Purpose
Show how a workflow moved through its steps, animated, with the detail of each step. Read-only.

## PipelineFlow
A workflow canvas, read top to bottom in one column. Each agent (Analyzer, Retriever, Synthesizer, Critic, Resolver, Output) is a frame with its name, a one-line role and "n steps, time, state". The steps of that agent are nodes stacked inside the frame, except the Retriever, Critic, Resolver and Output, whose nodes run left to right and wrap after six. Frames are centred on the widest one. An arrow joins each step to the one that ran next: inside a frame from node to node, between agents from frame edge to frame edge. Pipelines without agents are one column of nodes.

A node is a white card with the step number, the title and the time, and a small mark on its corner for the state. States: idle (design diagram), pending (faded), 
unning (spinner, accent border, moving dashes on the arrow into it), ok (check), warn, ail, skipped (dashed border). The arrow after a finished step turns dark. State is also written as text for screen readers. The selected step has a double outline. The canvas scrolls and follows the selected step, never the page.

### Full screen
The run page has a Full screen button next to the speed control. It uses the browser's Fullscreen API on the replay controls and the workspace together, so Play, Next step and the details bar keep working. The workspace then fills the screen (ill). Esc or the same button leaves it. The button is hidden where the browser has no Fullscreen API (iPhone Safari).

### Rounds
A step that runs again after a revision is one node, not a copy. The node says 2 rounds and the details bar opens with a Round 1 / Round 2 switch (the latest round is shown first). The arrow that goes back stays dashed and labelled 
evise. A Route that follows a Critic step and a Route that follows the Resolver are different nodes. collapseRounds.ts does the grouping and is tested.

### Details bar
Clicking a node slides a bar in over the right side of the workspace (28 rem, 94% on a phone) with that step's details: what it does, the function that runs it, and the recorded data. It closes with the close button or Escape, and Replay controls close it too. It does not open by itself while a replay plays. The canvas keeps the selected node clear of the bar. The same bar shows the catalog text on the How it works page.

Revisions: a dashed arrow on the right ("revise") goes back up to the Synthesizer when the Critic sends the draft back. A dashed arrow on the left ("next pass") enters an agent partway down when it runs a second time. A frame with no recorded steps reads "not run for this question". Steps with an unknown group go in "Other steps".

Every step is shown as three short blocks: What happened, What it did, Passed on. Passed on may carry a short list (the best rules, the clauses fetched, what differed). The Retriever's steps write these themselves. For every other step `truthguard/devtools/explain.py` words them when a run is read, from what the step already recorded, so runs recorded earlier get them too. Steps with more data keep it under a Full record section (open for Cross-check and the Resolver).
oute step that follows a Critic step belongs to the Critic; any other 
oute belongs to the Resolver. A frame's 
ow flag comes from the catalog. Arrows leaving a node in the middle of a row (a revision from there) cross its neighbours; this is accepted because revisions are rare. Own dotted canvas, no diagram library.
## StepDetail: three parts
A step that records what it did, what happened and what it passes on (the Retriever's six steps) is shown as three short blocks: What happened, What it did, Passed on. Passed on may carry a short list (the best rules, the clauses fetched). Other steps keep their own views. Runs recorded before the Retriever was split show their single Retrieve step as before.

## StepDetail: cross-check
The Cross-check step lists the conflicting pairs (each passage with document, type, clause, date, authority, in force or not, and its text, joined by the NLI confidence) and, below, every passage retrieved, collapsed to one line each with the text on open. An arrow that skips a frame goes around the side and is labelled skips ahead.

## useReplay
A small state machine (`index`, `phase`, `playing`) with play, pause, next step, restart, skip to end and jump. Time per step follows the recorded duration, bounded to 0.55-1.8 s, divided by the chosen speed. Reduced motion skips the waiting.

## StepDetail
For the chosen step: status, duration, what the step does and which function runs it (from the catalog), then the recorded data. Custom views for question steps (retrieval rankings, resolver steps and sources, Critic rounds, answer checks); a generic key-value view with a JSON block for the rest.

## Tokens
Ink, accent, status colours, `--dur-3`, `--ease-out`.

Code: `frontend/src/dev-mode/PipelineFlow.tsx`, `flowLayout.ts`, `useReplay.ts`, `StepDetail.tsx`. Tests: `PipelineFlow.test.tsx`, `flowLayout.test.ts`.
