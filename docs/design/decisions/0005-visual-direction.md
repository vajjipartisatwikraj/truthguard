# 0005: Visual direction and the graph layout

Status: Accepted (direction proposed by the design agent; font and layout chosen by the project owner)  
Date: 2026-12-06

## Context
The brief asks for a professional, minimal, attractive interface with consistent reusable components and no "AI" look. The Impeccable decision page and comp rounds were not run.

## Decision
- Restrained palette: cool neutrals, one ink, one blue; colour spent on status. Light only. See `DESIGN.md`.
- **Plus Jakarta Sans** (owner's choice). It is on Impeccable's list of defaults to question; the brief's explicit choice wins.
- Banned looks: gradients, glass, glow, gradient text, sparkle icons, icon tiles above headings, nested bordered panels, chat bubbles, "AI assistant" branding.
- The knowledge graph uses an **own layout** (owner's choice): connected groups laid out with a small force simulation, packed in rows to the screen's shape; documents without links in a grid underneath (hidden by default). No `d3`. Tested in `graphLayout.test.ts`.

## Consequences
- Dark theme, brand colours and logo are open. A different direction would change `tokens.css` only, if components keep using tokens.
- With 420 documents and 130 links, 190 documents have no link, so the graph is mostly pairs and small chains. That is the data, not a layout fault.
