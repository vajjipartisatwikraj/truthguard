Status: Not started  
Owner: (unassigned)  
Last updated: 2026-12-03

# Design principles

The few rules every design decision is checked against. Keep it to five or fewer. Agree them with the owner, then
reference them in reviews.

## Fixed by the owner

1. **Built from scratch.** No UI library; every component is ours and documented.
2. **Consistent.** The same thing looks and behaves the same everywhere.
3. **Responsive.** Every screen works from phone to wide desktop.
4. **User-friendly.** A new user can complete their main task without instruction.

## Proposed from the product (needs approval)

5. **Never hide uncertainty.** A status, its reason and the sources behind an answer are always visible, never behind a click.
6. **Make conflicts easy to compare.** When sources disagree, show them side by side with why one applies.

## How to use them

In a review, name the principle a finding violates. If two principles conflict, record the choice in `decisions/`.
