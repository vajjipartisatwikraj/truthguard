# Component: RunStory, StageGuide, WorkTag (Dev Mode)
Status: Built  
Owner: Dev Mode  
Last updated: 2026-12-23

## Purpose
- **RunStory** tells one recorded run in plain words: one entry per visit to a stage, in the order the run went, each with one to three sentences about what came out. It is the default view of a workflow replay and the sample on the How it works page. Use the diagram (PipelineFlow) when the reader needs every step at once.
- **StageGuide** lists a pipeline as designed: each stage's question, what it takes and gives, who does the work, and its steps one click away.
- **WorkTag** says who does the work in a step: Code, Language model, Local model or Search index.

## Anatomy
- RunStory entry: numbered marker (the stage's place in the pipeline), stage title, "round N" for a rewrite, state word and time, summary lines (the first one darker), "How it did it" disclosure with the steps, and a "Back to …" note when the run loops to an earlier stage. A question with several parts gets a heading per part.
- Step row (inside the disclosure): title, one-line summary, WorkTag, time, chevron. Opening it shows StepDetail without its heading.
- StageGuide entry: ink marker, title, WorkTags, the question the stage answers, Takes / Gives, and the steps disclosure (title, WorkTag, what it does, the function in monospace).

## States
RunStory entry: waiting (outlined marker, muted title, no text), running (accent marker with a slow pulse, "Working on it…"), done (ink marker), attention (warn marker; "Sent back" when the stage returned the draft), failed (danger marker), skipped (dashed marker). The rail turns ink below an entry that has finished.

## Behavior
RunStory follows the replay through `reached` and `running`; while playing, the entry at work is scrolled into view (`block: nearest`, instant with reduced motion). Without `reached` the whole run is shown as finished.

## Responsive behavior
One column at every width. Under 40rem the step row stacks its side (tag, time) under the text, and StageGuide's Takes / Gives labels sit above their text.

## Accessibility
The story is a labelled group of ordered lists; the entry at work has `aria-current="step"`. State is in words, never color alone. Step rows are buttons with `aria-expanded`. Disclosures are native `<details>`.

## Tokens used
`--c-ink`, `--c-text*`, `--c-surface*`, `--c-border*`, `--c-accent*`, `--c-warn*`, `--c-danger*`, `--c-resolved*`, `--c-neutral*`, `--s-*`, `--t-*`, `--w-*`, `--r-*`, `--bw`, `--measure`, `--lh-*`, `--dur-*`, `--ease-out`, `--c-focus`.

## Content
Summaries are built from the recorded detail in `dev-mode/story.ts` (one function per step key). Words are the product's: draft, claim, source, Resolver, sent back.

## Code
`frontend/src/dev-mode/RunStory.tsx` (`steps`, `pipeline`, `reached?`, `running?`, `follow?`, `label?`), `StageGuide.tsx` (`pipeline`), `WorkTag.tsx` (`by`), `story.ts` (pure, tested in `story.test.ts`).

## Review log
- [2026-12-23 Dev Mode redesign](../reviews/2026-12-23-dev-mode-redesign.md)
