Status: Built  
Last updated: 2026-12-06

# Auditor screens (read-only)

| Screen | Route | Contents |
|---|---|---|
| Overview | `/audit` | Audit chain check (verified or broken), figures, rules by outcome, latest passports |
| Conflict register | `/conflicts` | Every rule resolved as of the reference date; filter by outcome, search, "only differing values" |
| Rule | `/conflicts/rule?key=` | Outcome, reason, steps, all versions side by side |
| Evidence passports | `/passports` | Chain status, search, outcome filter |
| Passport | `/passports/:hash` | Summary, evidence, raw record, JSON download |
| Documents, Trust rules | `/documents`, `/trust` | Read only (form disabled) with the full change history |
