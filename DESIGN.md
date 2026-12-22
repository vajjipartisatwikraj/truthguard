---
name: TruthGuard
description: A calm, exact interface for policy answers that show their sources. Neutral surfaces, one ink, one blue, status carried by icon and word.
colors:
  canvas: "oklch(97.6% 0.003 245)"
  surface: "oklch(100% 0 0)"
  surface-2: "oklch(96.2% 0.004 245)"
  surface-3: "oklch(93.6% 0.006 245)"
  border: "oklch(91.5% 0.006 245)"
  border-strong: "oklch(83% 0.009 245)"
  text: "oklch(22% 0.016 250)"
  text-2: "oklch(41% 0.016 250)"
  text-3: "oklch(50% 0.014 250)"
  ink: "oklch(26% 0.03 250)"
  accent: "oklch(47% 0.15 255)"
  accent-soft: "oklch(95.5% 0.025 255)"
  status-consistent: "oklch(40% 0.1 155)"
  status-resolved: "oklch(41% 0.09 205)"
  status-unresolved: "oklch(46% 0.17 25)"
  status-not-covered: "oklch(42% 0.012 250)"
  status-clarify: "oklch(44% 0.1 70)"
  dev-flag: "oklch(82% 0.14 85)"
typography:
  display:
    fontFamily: "Plus Jakarta Sans Variable, system-ui, sans-serif"
    fontSize: "2.125rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Plus Jakarta Sans Variable, system-ui, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Plus Jakarta Sans Variable, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 600
    lineHeight: 1.2
  body:
    fontFamily: "Plus Jakarta Sans Variable, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Plus Jakarta Sans Variable, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.4
  mono:
    fontFamily: "ui-monospace, Cascadia Code, Consolas, monospace"
    fontSize: "0.75rem"
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  full: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "0 16px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    height: "40px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
    padding: "20px"
  status-badge:
    rounded: "{rounded.full}"
    height: "28px"
    padding: "0 12px 0 8px"
---

# Design System: TruthGuard

Status: **proposed and built**. The Impeccable decision page and comp rounds were not run (the brief said "start building", and the launcher could not load); the direction below comes from the brief and was checked in the rendered app at 390, 820 and 1280-1440 px. Tokens live in `frontend/src/styles/tokens.css`; this file records them and the rules for using them.

## Overview

An Operate surface: people ask, check, decide and audit. The interface is quiet so that the sources and the status stand out. Neutral cool-grey ground, white panels with hairline borders, one near-black ink for primary actions and one blue for links and focus. Colour is spent only on the five answer statuses and on the Dev Mode flag. Plus Jakarta Sans is the one typeface (named by the user). Numerals are tabular.

Scene: an analyst or staff member at a desk in daylight, often with several documents open; also a phone in a corridor. Light theme only for now.

## Colors

Strategy: **Restrained**. Neutrals carry a faint cool tint (hue 245-250). Ink (`oklch(26% 0.03 250)`) is for primary buttons, selected states and the logo. Blue (`accent`) is for links and the focus ring only.

Status colours always travel with an icon and a text label (never colour alone):

| Status | Colour | Icon |
|---|---|---|
| Consistent | green | circle-check |
| Conflict resolved | teal | merge |
| Unresolved | red | alert triangle |
| Needs clarification | amber | help |
| Not covered | grey | circle-slash |

The dark band with a yellow "Dev Mode" flag appears only on Dev Mode screens and on the navbar button. Nothing else uses the dev tokens.

## Typography

Plus Jakarta Sans Variable, self-hosted through `@fontsource-variable/plus-jakarta-sans` (no third-party request). Scale: 12, 13, 15 (body), 17, 20, 26, 34 px. Weights 400, 500, 600, 700. Headings 600-700 with tracking -0.01 to -0.025em; body measure capped at 68ch. Code, hashes and identifiers use the system monospace stack at 0.75-0.92em.

## Layout

4 px spacing scale (`--s-1` to `--s-16`). App shell: 56 px top bar, 232 px sidebar from 896 px up, content max 1216 px with 32 px padding. Below 896 px the sidebar becomes a left drawer opened from a menu button and padding drops to 16 px. Pages are panels on the canvas; a panel is never nested inside a panel (inner groups use a tinted fill, not a second border). Two-column areas use `auto-fit` and stack on their own.

## Elevation & Depth

Flat. Hairline borders (1 px) separate regions. Only floating layers (toast, dialog, drawer, graph search results) cast a shadow (`--sh-float`, offset and soft blur). No glow, no glass, no gradients.

## Shapes

Radius 4 px (tags, focus ring), 6 px (controls), 8 px (panels, dialogs), full (badges, switches, step markers). Icons are drawn in `ui/Icon.tsx`: 24 px grid, 1.75 stroke, round caps.

## Components

All components are written for this project in `frontend/src/ui` (global, reusable) and `frontend/src/domain` (answer, sources, escalation, passport). See `docs/design/components/`. Button heights 40 px (32 px small, 44 px on touch). Form controls share one border, hover and focus treatment (3 px soft blue ring). Tables scroll horizontally inside their panel and hide secondary columns on phones. Overlays trap focus, close on Escape and return focus.

Motion: 120-320 ms with an exponential ease-out; the pipeline replay is the one authored animation (steps run, the joining line fills, markers settle). `prefers-reduced-motion` removes the waiting and the transitions.

## Do's and Don'ts

Do:
- Name the status in words and an icon, every time.
- Show the document id, clause and date next to any value.
- Use tokens; add a token before adding a raw value.
- Keep one primary action per view.

Don't:
- Use gradients, glass, glow, gradient text, sparkle icons or chat-bubble styling.
- Put a kicker above a heading, or an icon tile above a heading.
- Nest bordered panels, or use a one-sided coloured bar on a box.
- Write marketing copy or give the system a persona.
- Import a UI library.
