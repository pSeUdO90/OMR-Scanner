# v26 desktop correction — 2026.027

- Restores the office desktop Data sync connection, Check Changes and preview controls by setting desktop mode in the launcher.
- Keeps website instances destination-only; administrator and server-side synchronization checks remain enforced.
- Adds the omitted v2026.026 Update History notes and this correction entry.
- Requires nonempty current-version release notes during frontend production builds.

Software-only update preserves the selected data folder, database, accounts, activation, port and LAN configuration. It does not replace office records with website data or apply a synchronization. Both sync peers still need compatible schemas before a reviewed transfer.

Validation: frontend production build and 96 tests passed; backend 720 passed, 2 skipped. Software-only upgrade from 2026.026 preserved disposable database and computer settings. Packaged runtime verified desktop sync enabled and flag-absent website destination-only; built history contains both 2026.026 and 2026.027 notes. Published asset checksums and update catalog verified. SHA-256: aafed7b1468a24edbb19dcbca66ca9019368811fe241778bc6b5de58fac4181c. Installed desktop software and live website were not modified.

## Website administration continuation

- Adds task progress, single-chapter bulk mapping, owner-key factory reset, and administrator-only Backup & Restore.
- Keeps Sign out visible at mobile widths.
- Provides root setup for automatic HTTPS renewal. See docs/Website-Administration-v27.md for restore compatibility and restart requirements.

## Profiles and communications

- Student/teacher profile details and photos; scoped student reports for teachers.
- Administrator AI configuration and reviewed single/bulk Key & Solution.
- Private notification credentials and previewed Email, WhatsApp and SMS sending.
- Backup & Restore icon and coloured question taxonomy labels.
