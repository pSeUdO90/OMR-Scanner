# GV OMR v2026.024

- Results sync checks the identities of logins referenced by incoming records. Unrelated accounts may differ between the office computer and the website.
- If an incoming Results record references a missing or conflicting login, the sync stops before transferring media and reports the record and account ID.
- Accounts sync still rejects conflicting account identities. A Results-only sync does not change accounts, passwords, or roles.
