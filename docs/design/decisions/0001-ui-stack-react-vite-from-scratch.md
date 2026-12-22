# 0001: UI stack is React with Vite, built from scratch

Status: Accepted  
Date: 2026-12-03  
Decided by: Project owner

## Context

The application has three roles with different screens and needs a consistent, responsive, user-friendly interface.

## Decision

- The front end is React built with Vite.
- No predefined UI library (Bootstrap, MUI and similar). Every component is built from scratch.
- The interface is responsive and consistent across all screens.

## Consequences

- We own every component, so each needs a spec, accessibility work and tests (see `components/`).
- More initial effort than adopting a library; in exchange, full control over look, behavior and bundle size.
- Accessibility and keyboard behavior are our responsibility and are checked with `/impeccable audit`.

## Notes

Choices that are not decided here (styling approach, state management, routing, icon source) need their own records.
