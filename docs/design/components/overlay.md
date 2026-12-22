Status: Built  
Last updated: 2026-12-06

# Components: Dialog and Drawer

## Purpose
`Dialog` for a short task that needs protected focus (escalate, decide, upload). `Drawer` slides in from the side: navigation on small screens (left), details (right). On phones a right drawer becomes a bottom sheet.

## Behaviour
Opens into a portal with a scrim. Focus moves to the element marked `data-autofocus` or the first focusable element and is trapped. Escape or a click on the scrim closes. Page scroll is locked. Focus returns to the opener on close.

## Accessibility
`role="dialog"`, `aria-modal`, labelled by the title. Close button has an accessible name.

## Rules
Use a dialog only when the task needs interruption. Anything that can sit on the page (filters, details) stays on the page.

## Tokens
`--c-overlay`, `--sh-float`, `--z-overlay`, `--r-3`, `--dur-2..3`.

## Code
`frontend/src/ui/Overlay.tsx`. Tests: `ui/ui.test.tsx` (Escape, focus return).
