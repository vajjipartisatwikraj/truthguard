Status: Decided (v1), partly verified  
Owner: Design  
Last updated: 2026-12-06

# Accessibility

Target: WCAG 2.2 AA.

## Built in
- Skip link, landmark regions, one `h1` per page, visible focus ring on every control.
- Status = icon + word. Form errors are linked with `aria-describedby` and announced.
- Dialogs and drawers: focus moves in, is trapped, Escape closes, focus returns to the opener.
- Tabs follow the arrow-key pattern. Tables have captions and header scopes. Switches and checkboxes use real inputs.
- Replay controls are buttons; step state is also in text for screen readers. The graph has a document finder as the keyboard route to any node.
- Reduced motion respected.

## Not yet verified
- No screen-reader pass (NVDA/VoiceOver) has been done. No automated axe run.
- Contrast was reasoned from the tokens, not measured on every pair.
