Status: Decided (v1)  
Owner: Design  
Last updated: 2026-12-06

# Typography

## Decided
- **Plus Jakarta Sans Variable**, chosen by the project owner, self-hosted via `@fontsource-variable/plus-jakarta-sans` (no third-party font request). System sans is the fallback.
- Monospace (system stack) for hashes, ids, clause references and JSON.
- Scale (`--t-xs` to `--t-2xl`): 12, 13, 15 (body), 17, 20, 26, 34 px. Weights 400, 500, 600, 700.
- Headings tighten tracking (-0.01 to -0.025em) and use `text-wrap: balance`. Body uses `text-wrap: pretty`.
- Body measure is capped at 68ch (`--measure`). Numerals are tabular (`font-feature-settings: 'tnum'`).

## Rules
- Page title is the only `h1` on a page. Panel titles are `h2`. Small grey labels above content are `h3`, never decorative kickers.
- Do not set text smaller than 12 px.
