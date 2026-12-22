Status: Built  
Last updated: 2026-12-06

# End User screens

| Screen | Route | Contents | Use case |
|---|---|---|---|
| Sign-in | `/login` | Three "Continue as" options (end user, knowledge admin, auditor) and a note that demo sign-in has no password | Choose a role |
| Ask | `/` | Question box, examples from the synthetic corpus, the answer, recent questions | Ask a policy question |
| Answer | `/questions/:id` | AnswerCard: status, value, sources, comparison of versions, how it was decided, escalation | Get a cited answer, escalate |
| My questions | `/questions` | Filter by status, table, pagination | Review history and escalation state |

States covered: empty history, loading skeleton, server error with retry, needs clarification (choose a region), unresolved (escalated automatically), not covered.  
Phone: single column, drawer navigation, answer table hides secondary columns.
