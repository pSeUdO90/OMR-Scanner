# OMR Windows updates

The Windows installer includes **GV OMR App**, a desktop launcher that opens
the app in the default browser. In **Update Settings**, choose the GitHub
repository and branch used to distribute updates. The default is
`pSeUdO90/omr-software-releases`, branch `main`.

**Check for Updates** reads `omr-components.json` at one commit of that branch.
It lists newer components independently. The operator chooses what to apply;
the launcher never pulls a source checkout or replaces a school's database.
If the Git catalog is not present, the launcher can still offer the existing
software-only release from that same repository.

- **Software**: installs the matching Windows release asset and verifies its
  SHA-256. It preserves activation and data settings. The previous program
  folder is temporary and is removed after verification; database backups are
  kept. Compatibility migrations built into a new software release may still
  run when that version starts.
- **Database schema**: applies additive schema changes to the existing SQLite
  database after making a backup. It does not import, replace, or sync student,
  exam, account, or result records.
- **Layout templates**: imports validated OMR Studio JSON as new versioned
  copies. Saved layouts and layouts linked to exams are not overwritten.

## Publishing

Software releases use `YYYY.NNN`, with a three-digit sequence: `2026.002`,
`2026.003`, and so on. The Windows updater and installer treat the new format as
newer than date-based releases from the same year. Launchers that predate this
change still use the old comparison, so run the updated installer manually
once on those PCs, keeping the existing data. Database and layout components
have their own versions.

On the LAN host, keep `Start OMR LAN.bat` and `OMR Port.txt` beside `OMR.exe`.
If the batch came from an older release that used port `5180`, replace it
with the current batch. Upgrades preserve the host's batch and settings
instead of enabling LAN mode on every computer. After restarting OMR, the
other computers connect to the host IP and the port in `OMR Port.txt`.

Publish the Windows package and `omr-update.json` together as a stable release
tagged `v<version>` in the configured repository. Commit the catalog to the
configured branch once the package is available. The catalog can list any
subset of components:

```json
{
  "schema": 1,
  "product": "OMR Software",
  "components": {
    "software": {
      "version": "2026.002",
      "sha256": "<64 lowercase hexadecimal digits for the Windows update EXE>",
      "notes": "Updated Windows launcher"
    },
    "database": {
      "version": "1.1",
      "path": "updates/database.json",
      "sha256": "<SHA-256 of the Git file's exact bytes>",
      "minimum_software": "2026.002",
      "notes": "Adds an index for exam-date lookups"
    },
    "layouts": {
      "version": "1.1",
      "path": "updates/layouts.json",
      "sha256": "<SHA-256 of the Git file's exact bytes>",
      "minimum_software": "2026.002",
      "notes": "Adds a revised template without replacing any saved layouts"
    }
  }
}
```

Database payload example:

```json
{
  "schema": 1,
  "operations": [
    { "type": "create_index", "table": "exams", "name": "ix_exams_exam_date", "columns": ["exam_date"] }
  ]
}
```

`add_column` uses `table`, `column`, and `affinity` (`TEXT`, `INTEGER`, `REAL`, or
`BLOB`). Columns added by this feed are nullable. Use cumulative, idempotent
operations so a site can skip intermediate database versions. For layouts, use
`{"schema":1,"layouts":[{"id":"stable-template-id","studio":{...}}]}` with the
complete exported OMR Studio document in `studio`. Use a new component version
for every change; each payload must be at most 512 KiB. Keep school data and
activation files out of the update repository.
