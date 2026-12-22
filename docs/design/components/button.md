Status: Built  
Last updated: 2026-12-06

# Component: Button, LinkButton, IconButton

## Purpose
`Button` runs an action. `LinkButton` looks the same but navigates (a router link). `IconButton` is icon-only and requires a `label`.

## Variants and sizes
| Variant | When to use |
|---|---|
| primary (ink) | The one main action in a view or dialog |
| secondary (outline) | Other actions |
| ghost | Low-emphasis actions: cancel, discard, back |
| danger | Destructive actions (outline red) |

Sizes: `md` 40 px, `sm` 32 px, 44 px on coarse pointers.

## States
Hover darkens (primary) or tints (others). Focus shows the 2 px blue ring. Disabled is 55% opacity and not clickable. `loading` shows a spinner, sets `aria-busy` and disables the button.

## Accessibility
Real `<button>` or `<a>`. Icon-only buttons set `aria-label` and `title` from `label`. Never use colour alone for the danger variant: the label says what it does.

## Tokens
`--c-ink`, `--c-ink-hover`, `--c-surface`, `--c-border-strong`, `--c-danger*`, `--r-2`, `--control-h`, `--control-h-sm`, `--tap`, `--dur-1`.

## Code
`frontend/src/ui/Button.tsx`, props: `variant`, `size`, `icon`, `iconEnd`, `loading`, `block`.
