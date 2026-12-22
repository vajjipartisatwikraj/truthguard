Status: Decided (v1, proposed visual direction)  
Owner: Design  
Last updated: 2026-12-06

# Color

The palette, how it is used, and how status is communicated. Values: `frontend/src/styles/tokens.css`, recorded in root `DESIGN.md`.

## Decided
- OKLCH values. Cool-tinted neutrals (hue 245-250) for canvas, surfaces, borders and text.
- **Restrained** strategy: one ink (primary buttons, selected states, logo) and one blue (links, focus ring). Colour is otherwise reserved for status.
- Five status colours (green, teal, red, amber, grey), each with a foreground, a tinted background and a border token.
- Light theme only. Dark theme is not built (open question 5, answered "light for the MVP").
- Dev Mode flag: dark band with a yellow flag. Used only in `dev-mode/` and on the navbar button.

## Rules
- Components use tokens, never raw colour values.
- Status is never conveyed by colour alone: every status has an icon and a word (`StatusBadge`).
- Text on white is at least 4.5:1 (`--c-text-3` is the lightest allowed text colour). Large text and icons 3:1.
- No gradients, glow or glass. The skeleton loader pulses opacity instead of sweeping a gradient.

## Related
`components/status-badge.md`, `decisions/0005-visual-direction.md`.
