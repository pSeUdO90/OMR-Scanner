# Code and database audit — 22 December 2026

Workspace: `E:/OMR Software/omr-scanner`. Changes remain uncommitted. No installation, website, release publication, or live dataset was updated.

## Scope and evidence

This is a broad source and database audit with implemented fixes, automated regression coverage, and an isolated before/after benchmark. It is not a claim that every line, hardware device, or deployment configuration has been exhaustively exercised. The source inventory covers 255 code files and approximately 44,600 lines across `backend/app`, `frontend/src`, `hosting`, `bridge`, `online-tagging`, `syllabus-collector`, and `scripts`, excluding dependencies and generated assets. Source inventory is a scope measurement, not a count of files manually reviewed line by line.

Reviewed paths include startup/migrations, model relationships, accounts and role enforcement, student import, exam listing and evaluation, scoring and publication, longitudinal performance, analytics settings and PDF generation, sync state persistence, frontend routing, backup tooling, and the standalone tools. Existing tests exercise additional workflows. Archived excluded work was not imported or enabled.

Evidence files:

- `docs/Code-Audit-Database.json`: all 47 model tables, columns, foreign keys, indexes, uniqueness constraints, and a read-only check of the configured local database. No student/account record values are exported.
- `docs/Code-Audit-Benchmark.json`: synthetic comparison of the original and revised exam-list implementations with identical returned responses.
- `backend/tests/test_code_audit.py`: seven new regression tests.
- Final backend result: 699 passed, two skipped; see validation below.

Verified pre-edit file backup: `E:/OMR Software/code-audit-backup-20261222-124802`. This contains the original contents of edited existing source files and the original Git status. It is a scoped source backup, not a runtime database/media backup.

## Corrected findings

| Finding | Consequence | Correction |
| --- | --- | --- |
| Partial exam analytics overrides replaced whole nested settings sections | Unrelated institution settings silently reverted to defaults | Deep merge the institution settings and the exam override before validation |
| PDF cache identity used score totals, cohort count, and settings revision | Changes to identity, question outcomes with unchanged totals, peer evidence, guidance, notes, or targets could reuse an outdated PDF | Hash the current complete snapshot, effective settings, and approved guidance; exclude generation timestamp |
| Cache lookup preceded current publication validation | A previously generated PDF could be returned through report creation after an exam stopped being published | Build and validate the current snapshot before cache lookup |
| Exam list loaded every scan and its stored payload just to compute counts | Memory and response work grew with the number of scans | Group counts in SQL and do not hydrate scan rows |
| Exam tagging queried every exam, then lazily loaded concepts for individual questions | Hundreds of SQL statements for an ordinary exam list | Use an EXISTS query and batched tag/teacher reads; reuse one row formatter for list and detail paths |
| Student import repeatedly looked up the same students and assignments | Avoidable database work during uploads | Reuse batched student lookups and one validation per distinct class/section pair under the writer transaction |
| Student import discarded the canonical result of class/section validation | Accepted input such as section `a` could be saved differently from registered section `A` and fail later exact matching | Save the validated registry spelling |
| Performance report loaded assignments and attempt approvals outside the requested scope | Extra work from unrelated exams and students | Filter sheet/date/type/syllabus queries in SQL, scope approvals to the history, and join study-action concepts in one read |
| Windows sometimes denied atomic sync-state replacement while another reader/scanner held the destination | A short file-sharing conflict could stop a synchronization | Bounded retries for PermissionError, retaining atomic replacement and preserving the original on failure; temporary files are cleaned up |
| Large screens were eagerly imported in the application entry point | Users downloaded editor/report functionality before opening it | Load routes on demand, with a loading boundary for the student portal |
| Database migration implementation lived in the HTTP entry module | Startup, routing, and schema changes were tightly mixed | Move the existing additive upgrade implementation to `backend/app/schema_migrations.py`, preserving the startup wrapper and existing migration tests |
| Disabled student bulk-account deletion retained a large unreachable implementation below an unconditional rejection | Misleading dead code described a forbidden operation | Remove unreachable implementation and unused imports; retain the rejection behavior |
| PDF tests wrote previews into the reviewed documentation samples directory | Test runs could overwrite samples and remove old preview pages | Send previews to pytest temporary directories |

The PDF cache now computes a fresh data snapshot even on a cache hit. This trades some database work for correct validation/invalidation, while still avoiding repeat PDF rendering. Existing download URLs retain their existing retention behavior; the change specifically validates report creation and regeneration.

## Measured performance

| Measurement | Before | After |
| --- | ---: | ---: |
| Main frontend JavaScript bundle | 616.36 KB | 284.72 KB |
| Main frontend JavaScript, gzip | 183.13 KB | 89.70 KB |
| Exam-list SQL statements, synthetic 40-exam dataset | 444 | 5 |
| Exam-list measured execution time | 1.2323 s | 0.0595 s |
| Peak tracked Python allocation in that request | 9,971,602 bytes | 530,762 bytes |

The benchmark used 40 exams, 4,000 scans, and 400 tagged questions in a separate temporary database. It compared the backed-up original source against the revised implementation and asserted identical serialized responses. Timings include allocation-tracing overhead and are a single local benchmark, not a production latency guarantee. JavaScript moved into route chunks; it was not removed from the application.

## Database review

The configured local SQLite database was opened in read-only/query-only mode. Its integrity check returned `ok`, its foreign-key check returned no violations, and all 47 expected model tables were present. This result applies only to the database selected by this checkout's data pointer; it is not an inspection of the separate hosted academic dataset or every installed copy. No private configuration was copied.

The main relationships are students → exam sheets → question results, exams → layout/subject maps/syllabus/roster, curricula → hierarchical syllabus nodes → question mappings/concept links, accounts → sessions and student/teacher links, plus additive analytics settings/reports/follow-up tables. Student roll numbers and account usernames are unique; student login links are one-to-one. Foreign-key declarations and application reference checks both matter to data consistency.

Twenty-six foreign-key columns in model metadata lack an index with that column first. These are candidates for query-plan review, not a recommendation to add 26 indexes blindly. Many are low-volume audit/author fields; every additional index also costs write time and space. The inventory identifies each candidate. Existing high-use exam/sheet/mapping/session foreign-key indexes are retained.

The regular SQLAlchemy engine does not explicitly enable SQLite foreign-key enforcement for each connection; sync/reset code enables it separately. A clean foreign-key check today does not guarantee future enforcement. Changing that globally requires a reviewed migration and checking deletion order across all workflows. This audit deliberately did not switch the live database's constraint or journal configuration.

## Prioritized follow-up findings

These findings remain open and should not be described as fixed by this change:

1. **Analytics comparison consistency.** `analytics/service.py::_history` and `routers/analytics.py::cumulative_series` compare global marks and maximum score. They do not use the full section-specific JEE marking rules used by `profile_analytics.py`. Cumulative accuracy also uses right/wrong counts without partial-credit counts. Align these report families with a shared, explicitly tested comparability definition before relying on mixed-scheme cumulative comparisons. This was identified by static review, not a production-data discrepancy.
2. **Hypothetical score scenarios.** `analytics/service.py::_scenarios` assumes five skipped/wrong answers exist and uses the global scheme. It can present impossible conversions on a small or mixed-section test. Bound conversions to available outcomes and calculate section-specific gains, while retaining the distinction between hypothetical gains and actual marks.
3. **Database enforcement and account deletion.** Introduce per-connection foreign-key enforcement only after a migration/cleanup rehearsal on a backup. Review account deletion against retained teacher/audit/analytics references, rather than assuming ORM cascades cover every relationship.
4. **Migration reliability.** Add a schema version ledger and explicit migration diagnostics. Startup currently attempts additive migrations and suppresses some OperationalError exceptions outside hosted mode. The extraction into `schema_migrations.py` reduces coupling but does not change that policy or provide full migration history.
5. **Settings concurrency.** Analytics settings/override saves read a revision and then write without the shared SQLite writer lock used by master-data changes. Add concurrent-save regression coverage and map conflicts consistently instead of exposing a database uniqueness error.
6. **Bounded list/read work.** Students, exams, and several catalog endpoints remain unpaginated. The student portal still reads sheets separately for each exam; peer reads overlap between performance report layers. Add pagination and shared request-scoped data loading with API compatibility tests.
7. **Frontend session races.** Review stale background account-refresh responses around logout/account switching and transient startup network failures. Existing refresh logic does not cancel requests or discard responses associated with an older token. Browser-level regression coverage is needed.
8. **Large modules and parallel report paths.** The exam router, PDF/report renderers, OMR editor, and evaluation panel remain large. Separate orchestration from domain services incrementally. Several report families calculate related metrics independently; consolidate shared formulas before removing whole renderers or legacy tools. AST inspection found no exactly duplicated substantial Python function bodies, which does not rule out semantic redundancy.

## Validation and operational limits

- Initial frontend production build and 88 tests passed. The initial main bundle exceeded Vite's 500 KB warning threshold.
- Revised frontend production build and all 88 tests passed; no chunk-size warning remained.
- PDF layout lab: 19 tests passed. Online tagging: 6 tests passed.
- Focused existing backend set: 43 tests passed. Sync/device/new regression set: 42 tests passed. The strengthened seven-test regression file also passed separately.
- Final full backend suite: **699 passed, two skipped**, in 228.14 seconds. The dedicated temporary directory was outside the repository so device-owner key tests obeyed their existing safety rule. XML results: `E:/OMR Software/code-audit-backup-20261222-124802/backend-final.xml`.
- SQLAlchemy/model inventory and configured local database integrity/reference checks completed. Source whitespace checks and AST checks for code following unconditional exits completed.

The initial backend run had 690 passed, two failed, and two skipped. One failure was the transient Windows replacement error now addressed. The other was caused by this audit placing pytest's first temporary directory inside the repository; the device-owner tool correctly rejected creating its private test key there. Subsequent checks use new directories outside the repository; no safety rule was relaxed.

The initial legacy PDF tests regenerated sample PDFs/PNGs in `docs/analytics-v2/samples` before the test-output problem was corrected. Those generated artifacts were already modified before this task and their exact pre-run contents were not included in the scoped source backup. They have not been reset or replaced with older consolidation samples. Further PDF tests now leave them alone.

No browser interaction, scanner-feeder hardware, installer build, remote deployment, external API integration, or large live-data load test was performed. The PHP online-tagging integration harness was not run; its JavaScript and Apps Script tests were run. Separate legacy/embedded Studio assets were not exhaustively inspected line by line. The only remaining test warning observed in focused checks is a dependency deprecation concerning Starlette/AnyIO.

Release metadata was already `25` in both manifests at the start, while older handoff instructions describe the v2026.024 baseline. Both manifest files were preserved without an audit-driven version change.
