Status: Built  
Last updated: 2026-12-06

# Components: Field and form controls

## Purpose
One look and one behaviour for every input in the app.

## Components
- `Field`: label, control, hint or error. Generates the id and wires `aria-describedby` and `aria-invalid` onto its child. Optional fields say "optional" in the label.
- `TextField`, `TextArea`, `Select`: same border, hover, focus (3 px soft blue ring) and error treatment. `Select` is a native select with a drawn chevron.
- `Checkbox`, `Switch`: a hidden real input plus a drawn box or track. Hint text sits under the label.
- `SegmentedControl`: one choice from a few options, always visible, built on radio inputs. Optional counts.
- `FileDrop`: drag or choose a file, checks extension and size before upload, shows errors inline.

## States
Default, hover, focus, error, disabled. The error message uses the alert icon and `role="alert"`.

## Responsive
Controls are full width in their container; 44 px high on coarse pointers.

## Accessibility
Every control has a visible label (or an `aria-label` where the layout is a toolbar). Focus rings are never removed. The switch uses `role="switch"`.

## Tokens
`--c-border-strong`, `--c-focus`, `--c-accent-soft`, `--c-danger`, `--c-ink`, `--r-1..2`, `--control-h`.

## Code
`frontend/src/ui/Form.tsx`. Tests: `ui/ui.test.tsx` (Field wiring).
