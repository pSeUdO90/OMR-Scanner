# Website administration — v2026.027 continuation

- Shared request progress, plus measured progress for backup, restore upload/review and reset. Indeterminate bars mean server work has no measurable percentage.
- Sign out stays visible on narrow screens; role-management route and APIs remain administrator-only.
- Exam mapping can assign every question to a selected chapter with preview confirmation, revision checking and audit history.
- Backup & Restore replaces the website sync menu. ZIP files include the database and referenced media, version, UTC timestamp and checksums. ZIPs stay private on the VPS and can be downloaded locally. They exclude session tokens and runtime secrets. This does not upload private backups to shared hosting.
- Restore accepts app-created ZIPs of the same release and exact schema. Upload/review is non-destructive; scheduling requires the administrator password and typed confirmation. Apply occurs at the next container restart with a pre-restore rollback ZIP. Restored account passwords apply and sessions are revoked. No live data is restored during validation.
- Factory reset requires the configured owner administrator, a 43-character privately provisioned key, current scoped preview and typed confirmation. A verified private backup precedes changes. Key attempts are rate-limited. No email integration.

## VPS setup

Run hosting/production/finalize.sh with the approved full commit as root. It builds before downtime, provisions a private key at /root/omr-factory-reset-key.txt (never prints it), tests webroot certificate renewal, stops the app, backs up data and starts the candidate. A startup failure returns the old image/config and backed-up data. Keep the owner key separate from downloadable backups.

Certificate renewals use the system certbot.timer and an Nginx deploy hook. setup-renewal.sh verifies public HTTP challenge serving, production issuance and a staging renewal dry run; it does not configure mail.

## Validation

Frontend production build passed; 98 frontend tests passed. Full backend: 740 passed, 2 skipped. Isolated tests cover archive safety, roundtrip media, denied roles/origins, changed archives, interrupted restore, scoped reset/key rate limits, and mapping revision conflicts. Public deploy and certificate renewal are verified separately after the root setup runs.
