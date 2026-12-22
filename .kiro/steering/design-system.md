---
inclusion: fileMatch
fileMatchPattern: "frontend/**"
---

# Front-end rules for TruthGuard

- Stack: React with Vite. **Do not add UI libraries** (no Bootstrap, MUI, Chakra, Ant and similar). Every component is built from scratch.
- The interface must be responsive (phone to wide desktop), consistent, and user-friendly.
- Components use design tokens only; never raw colors, sizes or durations in component styles.
- Design documentation lives in `docs/design/` (index: `docs/design/README.md`). Product context and visual tokens are in
  `PRODUCT.md` and `DESIGN.md` at the repository root.
- Keep the docs in step with the code: a new or changed component, pattern or screen is not finished until its document
  (from `docs/design/templates/`) is written or updated and `docs/design/CHANGELOG.md` has a line.
- For design work use the Impeccable skill. After UI changes run `critique` and `audit` on the target and summarize in `docs/design/reviews/`.
- Record choices a future reader would question in `docs/design/decisions/`.
