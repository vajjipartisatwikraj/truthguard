# 0003: Demo sign-in by role, real server-side checks

Status: Accepted  
Date: 2026-12-06  
Decided by: Project owner

## Context
The MVP should not spend effort on sign-up and passwords. After sign-out the user wants three choices ("Continue as end user / knowledge admin / auditor") that sign in directly.

## Decision
- `POST /api/auth/demo-login {role}` (only when `DEMO_AUTH=1`, the default) issues a signed session (JWT, HS256) in an `HttpOnly`, `SameSite=Strict` cookie. The secret comes from `TRUTHGUARD_JWT_SECRET`, or is random per process.
- Every route checks the role on the server. The UI hides what a role cannot use, but the UI is not the control.
- Writes need the `X-TruthGuard-CSRF: 1` header (blocks cross-site form posts).
- `/demo/:role?next=/path` signs in and goes to a path inside the app (used for demos and screenshots; `next` must be a relative path).
- Roles: end user (ask, escalate), knowledge admin (documents, review queue, escalations, trust rules; may also try questions), auditor (read-only registers and passports).

## Consequences
- Anyone who can reach the server can pick any role. This is intentional for the MVP and is labelled on the sign-in screen. Set `DEMO_AUTH=0` and add real authentication before production.
- Rejected: token in `sessionStorage` (readable by scripts), a default signing secret (guessable).
