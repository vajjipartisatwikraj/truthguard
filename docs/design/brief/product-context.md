Status: Draft  
Owner: (unassigned)  
Last updated: 2026-12-03

# Product context

What has been stated so far. This is the input for `/impeccable init`, which turns it into `PRODUCT.md` after an interview.
Nothing here is invented; items marked *assumption* need confirmation.

## What the product is

TruthGuard answers policy questions from versioned documents (policies, amendments, circulars, FAQs). It detects
conflicts between versions, decides which source applies, cites every claim, and says "cannot resolve" instead of
guessing. Every answer has a verifiable evidence passport.

## Users and what they do (from the use case diagram)

| Role | Use cases |
|---|---|
| **End User** | Ask a policy question; get a verified, cited answer; view the conflict report; escalate an unresolved question |
| **Knowledge Admin** | Upload and version documents; configure trust rules; handle escalated questions (*assumption*) |
| **Compliance Auditor** | View conflict reports; inspect the evidence passport |

## What the interface must show (from the system)

Answer statuses: **Consistent**, **Conflict resolved**, **Unresolved**, **Not covered**, **Needs clarification**.
Each answer carries: the value, the sources used and not used with the reason, the rule applied, the as-of date and scope,
and a passport (JSON, with a verified hash chain). Escalated questions need an owner and a resolution.

## Constraints stated by the owner

- Front end is **React with Vite**.
- **No predefined UI libraries** (no Bootstrap, MUI or similar). All components are built from scratch.
- **Responsive** across screen sizes.
- **Consistent** across the whole application, and **user-friendly**.
- Design quality is guided by the Impeccable skill; design documents are maintained throughout (this folder).

## Platform

Web (desktop and mobile browsers). The API behind it is FastAPI (see the project README).
