# Profiles, notifications and AI review — v27

Student and teacher profiles add name, DOB, contact email, phone, avatar and still photo smaller than 200,000 bytes. Photos are sanitized and stored in SQLite, so verified database backups include them. Admins manage student batch, subjects, class and section. Self-service contact email is separate from administrator-controlled login/recovery email.

Student profiles link admins to existing results/reports/analytics. Assigned teachers can view only published results and reports for their teaching subject with recorded class/section scope. Historical records lacking verified cohort/roster scope stay hidden from teachers.

General Settings now includes administrator-only AI credentials for ChatGPT, Claude and compatible third-party APIs, plus SMTP email, WhatsApp Cloud and Twilio SMS notification configuration. Credentials stay in private server files outside downloadable database/media backups. Notification sends require exact-recipient/message preview and explicit confirmation; uncertain sends are not automatically retried. Provider acceptance is not a delivery receipt. Configure real credentials privately after deployment.

AI Key & Solution works for a single question and selected questions with progress and review-before-save. Stale suggestions cannot overwrite a changed question. Generation sends selected question text/images to the configured service only on explicit request. Connection checks send no questions.

Backup & Restore has a menu icon. Question taxonomy uses distinct rounded coloured badges with white text.

Validation: direct production frontend build and 99 tests passed; full backend759passed2skipped; final affected backend53passed and frontend typecheck passed. External delivery/AI calls mocked; no real messages sent. No school data modified by validation.
