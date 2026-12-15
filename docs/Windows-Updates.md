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
In the full Windows installer, check **Enable LAN hosting on this computer**
only on the main PC. For upgrades, select the existing software folder and
**Keep existing data**. Setup keeps existing LAN hosting enabled. The other
PCs only need a browser and access to the same Private network.
If the batch came from an older release that used port `5180`, replace it
with the current batch. Upgrades preserve the host's batch and settings
instead of enabling LAN mode on every computer. After restarting OMR, use
the URL shown under **Other PCs** in the host's launcher. It includes the
host's detected IPv4 address and the running port from `OMR Port.txt`.

If an older launcher cannot connect and its bundled Python reports
`CERTIFICATE_VERIFY_FAILED`, install `2026.005` or later manually once. The
Windows updater now uses native certificate trust to verify GitHub. If Windows
still cannot verify the chain, check the system date and have IT check the
network's certificate configuration.

### Publish a software update from Windows

1. Change `release.json` to the next version and describe the changes in
   `features`. Stage the files you want to ship, including any new source files
   and `release.json`. The publisher uses that staged selection; if nothing
   is staged, it shows the modified tracked files and any new publisher files
   for review. Other new files must be staged explicitly.
2. From your signed-in PowerShell, run `& '.\Publish OMR Update.bat'`.
   Type the displayed version tag
   to confirm. If GitHub CLI is not signed in, run
   `gh auth login --hostname github.com --git-protocol https --web` yourself.
   If Git has no commit author, the batch also asks for a name and email and
   saves them for this repository only.
3. The publisher builds and tests an isolated snapshot of the reviewed Git
   tree. It commits and pushes that exact tree and tag, uploads the update,
   verifies the assets, and updates only the `software` entry on `main` in the
   release repository. Running it again after an interrupted publish reuses the
   verified build; it will not overwrite a different package with the same tag.
4. On the main PC, use **Check for Updates** to confirm the new version is
   offered. PCs accessing OMR through that host do not install it separately.

Use `& '.\Publish OMR Update.bat' --check` to preview the selection, or
`& '.\Publish OMR Update.bat' --build-only` to build explicitly staged or
committed source without committing, tagging, or publishing. Verified
software-only packages live under `.omr-releases`; temporary build and test
installations are removed. A new copy of the full setup is not built.

Use `& '.\Publish OMR Update.bat' --full-setup` to build a single offline
installer from explicitly staged or committed source, without publishing it.
The installer is written to the project folder and does not include school
records, scans, or this PC's activation settings.

The batch uses the existing Windows packaging tools on the release PC and the
Python 3.12 environment with `backend/requirements.txt` installed. On another
build PC, set `OMR_RELEASE_PYTHON` if needed and use `--toolkit`, `--setup-source`,
and `--runtime` to point to that PC's Windows compiler inputs and portable
Python runtime. See `--help` for the options.

### Catalog format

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

When LAN hosting is configured but no active Private-network IPv4 address is available, the desktop launcher starts OMR on localhost only. It leaves Windows network profiles, firewall rules and LAN configuration files unchanged. Restart on an available Private network to resume LAN hosting.


## Local version policy

Keep unpublished local changes under 2026.015. Increase the version only when publishing a new online release, as requested by the software owner.
