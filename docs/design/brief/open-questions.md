Status: Draft  
Owner: (unassigned)  
Last updated: 2026-12-03

# Open questions

Decisions needed before visual design starts. Answer them in `/impeccable init`; record outcomes in `decisions/`.

| # | Question | Why it matters | Answer |
|---|---|---|---|
| 1 | Who exactly are the end users (staff, customers, both) and in what situation do they ask? | Sets tone, density, and how much explanation an answer needs | |
| 2 | Is the interface for one organization or several (white-label)? | Affects theming and tokens | |
| 3 | How much brand identity exists (name, logo, colors, tone)? | Starting point for the visual system | |
| 4 | Which devices matter most: desktop, tablet, phone? | Decides which layout is designed first | |
| 5 | Light only, dark only, or both? | Doubles the color work if both | Light only for the MVP |
| 6 | Which languages must the interface support? | Text length, direction, fonts | |
| 7 | Accessibility target (for example WCAG 2.2 AA)? | Contrast, focus, keyboard, motion rules | |
| 8 | Who handles escalations, and is there a notification channel? | Admin screens and flows | Knowledge admins. No notification channel yet (they see the queue). |
| 9 | How do users sign in (single sign-on, passwords)? | Entry screens and error states | MVP: choose a role, no credentials (decision 0003) |
| 10 | Are evidence passports exported as PDF from the UI, or JSON only? | Auditor screens and print styles | JSON download only |
| 11 | Expected data volume (documents, conflicts, questions per day)? | Table, search and pagination needs | |

