# TruthGuard design documentation

The single place for everything about how the TruthGuard interface looks, behaves and is built. It is kept in step
with the code: a UI change is not finished until the matching document is updated.

## How this relates to Impeccable

The Impeccable design skill (`.kiro/skills/impeccable/`) reads two files at the **repository root**:

| File | Created by | Holds |
|---|---|---|
| `PRODUCT.md` | `/impeccable init` | Who the product is for, what it must do, constraints |
| `DESIGN.md` | `/impeccable document` (or `shape`/new work) | The visual system: tokens, typography, components, rules |

These two are the **source of truth** for product context and visual tokens. This folder holds everything else
(principles, foundations, component specs, patterns, flows, screens, decisions, reviews). Do not copy token values
here; link to `DESIGN.md`. They do not exist yet; they are produced in the next step with the owner.

Impeccable also keeps working files in `.impeccable/` (config, critiques, design sidecar). Leave that folder to the tool.

## Map

| Folder | What belongs there |
|---|---|
| [`brief/`](brief/) | Product context and constraints given so far; open questions to settle before design |
| [`principles/`](principles/) | The few rules every design decision is checked against |
| [`foundations/`](foundations/) | Color, typography, spacing and layout, shape and elevation, iconography, motion, responsive behavior, accessibility, content and voice |
| [`tokens/`](tokens/) | How design tokens are defined and consumed (values live in `DESIGN.md`) |
| [`components/`](components/) | Catalog and one spec per component, all built from scratch |
| [`patterns/`](patterns/) | Reusable solutions that combine components: forms, tables, status, empty/loading/error, confirmation |
| [`flows/`](flows/) | User journeys per role |
| [`screens/`](screens/) | Screen specs per role (`end-user/`, `admin/`, `auditor/`) |
| [`decisions/`](decisions/) | Decision log, one short record per decision |
| [`reviews/`](reviews/) | Dated summaries of critiques and audits |
| [`templates/`](templates/) | Blank templates for the documents above |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed in the design docs and when |

## Working rules

1. **Before UI work:** read the relevant principle, foundation, component or screen doc, plus `PRODUCT.md` and `DESIGN.md`.
2. **During:** if the work needs a new or changed rule, token, component or screen, write or update its doc in the same change.
3. **After:** run `/impeccable critique <target>` and `/impeccable audit <target>`, fix what they find, then add a short
   summary to `reviews/` (what was reviewed, key findings, what was fixed, what was deferred and why).
4. **Decisions:** anything a future reader would ask "why?" about gets a record in `decisions/` from the template.
5. **Changelog:** add one line to `CHANGELOG.md` for every meaningful change to these docs.

## Conventions

- Every document starts with `Status`, `Owner`, `Last updated`. Status is one of `Not started`, `Draft`, `Agreed`, `Implemented`.
- File names are lowercase with hyphens. Decisions are numbered `0001-short-title.md`. Reviews are `YYYY-MM-DD-target-critique.md` or `-audit.md`.
- A document describes the current truth. History belongs in the changelog and the decision log.
- No UI libraries: every component is specified here and built from scratch (see decision 0001).

## Status board

| Area | Status |
|---|---|
| Brief and open questions | Draft |
| Principles | Not started |
| Foundations (9 documents) | Not started |
| Tokens | Not started |
| Components (catalog) | Draft |
| Patterns (catalog) | Draft |
| Flows (catalog) | Draft |
| Screens (catalog) | Draft |
| Decisions | 2 recorded |
| Reviews | None yet |
