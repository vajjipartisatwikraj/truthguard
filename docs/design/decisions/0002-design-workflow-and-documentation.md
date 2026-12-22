# 0002: Design workflow uses Impeccable and living design documents

Status: Accepted  
Date: 2026-12-03  
Decided by: Project owner

## Context

Design quality and consistency have to hold up over many screens and many changes.

## Decision

- Use the Impeccable design skill (`.kiro/skills/impeccable/`) for design, critique and audit.
- Product context and visual tokens live in `PRODUCT.md` and `DESIGN.md` at the repository root.
- All other design documentation lives in `docs/design/` and is updated in the same change as the UI it describes.

## Consequences

- Each UI change includes a documentation change, a critique and an audit.
- The Impeccable launcher downloads a small native engine on first use (verified against bundled checksums).
- The skill's optional account sign-in is not used.
