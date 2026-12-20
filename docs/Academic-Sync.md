# Two-way Academic Studio synchronization

The desktop and academic website retain independent databases. In the Windows
app, open **Settings → Data sync**. The destination is
`https://academic.jeeneetprep.in/`; the legacy OMR website is not a destination
in this edition. Sign in with an academic website administrator account. The
password is not saved. Windows protects the resulting session for the current
Windows user. Reconnect after its expiry.

Select the categories to synchronize, then preview. Categories cover masters
and students; login accounts; teachers and allocations; syllabuses; exams,
rosters and layouts; the Syllabus workspace, question bank, tags and menu
visibility; sheets, results and learning records; and analytics settings,
reports and follow-up records. Computer configuration, license files, local
sessions and the application logo remain local.

Each category is a complete set of records, not a field-by-field merge. The
last matching category version determines which direction a later change can
travel. The first differing version, or changes on both sides, require choosing
which complete category to retain. This also applies its removals. Preview and
confirmation are required before applying anything. Simultaneous edits after
preview stop the operation. No scheduled automatic overwrite is enabled.

Both receiving databases are backed up privately before their first change.
Media is transferred in chunks, checked by SHA-256, and stored without deleting
existing originals. Account imports preserve the selected source's password
hashes and revoke receiving sessions; sign in again afterward. No credentials
or school data are included in the downloadable app update.

Related categories may need to be selected together. Conflicting numeric IDs,
changed natural identities, missing files or inconsistent references stop the
operation. These need reconciliation rather than guessing which student or
exam a result belongs to. Removing master identities requires all categories
in the same receiving transaction. Renamed identity keys can therefore require
manual reconciliation before synchronization.

Transfers support files up to 512 MB, in 2 MB chunks, and receiving record
transactions up to 28 MB. The destination computer and this computer must stay
awake and connected. If a connection fails after one receiving transaction has
completed, preview again: completed categories are detected instead of blindly
reapplying the old preview. Transactions are atomic within each database; an
internet connection cannot provide a single atomic commit across both PCs.

Backups are under the receiving data folder at
`private/academic-sync/backups/`. Restore the database with that application
stopped; copied media originals are retained. Keep this private folder out of
public hosting and source releases.

## v2026.022 connection and transfer checks

Test connection checks website availability, backend readiness and the saved administrator session. The UI receives a timeout within 20 seconds. Sync shows its phase, current category, file count and chunk bytes. Destination preflight validates all records before any file transfer. Already present media is copied locally into the verified media store instead of uploaded again. Downloads reuse an export manifest rather than rehashing the whole category for each chunk. Sync will not delete receiving login accounts: choose the copy containing them or leave Accounts unselected. Both desktop and receiver require protocol 2 (v2026.022 or later).
