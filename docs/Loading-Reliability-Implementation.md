# Loading and reliability implementation — source validated; matched browser validation incomplete

Workspace: E:/OMR Software/omr-scanner. Release metadata remains 26, as found at the start of this task. Existing v26 feature edits were preserved; this performance task does not import further archived features. A separately authorized live PHP bridge fix was applied; v26 frontend/backend, installed software and runtime datasets were not updated.

Verified pre-edit source backup: E:/OMR Software/speed-implementation-backup-20261222-193529 (398 files, verified by SHA-256).

## Environment and baseline

The original 52-page audit is preserved under docs/website-speed-audit. Its local measurements used a frontend preview forwarding to an existing service, not this checkout's backend. Read-only checks during this task confirmed version 2026.025 at the existing services on 5175 and 5185 and in the public academic-release.json. Source manifests contain 26. Differences between those environments cannot be attributed solely to these source changes.

The owner authorized the Chrome harness and saved sign-in profile. The recorded pass contains 312 full observations and 100 navigation attempts; six full observations are excluded Question Bank entries. Charts and detailed results are in docs/website-speed-audit/implementation. Local browser results use an old backend and contain endpoint failures; they are not clean validation of this source backend. Student-only portal remains excluded.

## Confirmed findings and changes

- Branding hooks previously generated fresh timestamp URLs on mounts and focus. General settings maintained a separate logo URL, and the logo endpoint sent no-store. Branding now shares one external store, uses a content revision, validates with ETag/304, and memoizes content hashing by file metadata. Updating/resetting the logo publishes the server's new URL. Hosted middleware retains no-store for private API responses.
- Reference GETs now deduplicate concurrent reads and cache successful reference data for 30 seconds in memory, scoped to the exact account session. Mutations and token changes clear the cache. Late responses cannot repopulate cleared cache entries or overwrite a newer account session. Failed requests are not cached.
- Create exam no longer downloads the full exam list. Saved templates become visible independently of editor reference loading, and student choices are deferred until editing. Student profiles load identity first and defer individual-results work until that tab is opened.
- Student directory has server-filtered bounded pages. The exam preview now uses grouped sheet counts and batched tagging instead of hydrating scans. Existing list APIs retain their response contracts.
- Embedded Studio keeps its stable iframe URL during Studio navigation. The preview request no longer serially blocks full bootstrap; existing navigation flush and revision checks are retained.
- Hosting error logs contain bursts of mysqli_sql_exception during the baseline audit window. They did not include numeric error codes or request correlation. This establishes database exceptions, not their underlying cause. The prepared PHP change logs only exception class, numeric code, SQLSTATE and correlation ID. It does not log SQL, credentials, record bodies, or exception messages.
- Worker liveness is now independently refreshed while workers process requests. Existing per-request lease heartbeats and concurrent claim/completion requests remain intact. Writes are never automatically retried.

## Validation status

- Final frontend production build and TypeScript check passed. Main entry bundle: 287.23 KB (90.64 KB gzip); pages remain split into separate chunks.
- Frontend regression suite: 96 passed, including request deduplication, expiration, account isolation, invalidation, branding revision updates, relay polling admission, aborts and one-shot writes.
- Focused speed endpoints/migration tests: passed.
- PHP 8.2 lint: both bridge copies passed.
- Full backend suite: 719 passed, 2 skipped, one existing dependency deprecation warning. Log: E:/OMR Software/speed-implementation-backup-20261222-193529/backend-verified.log. The later standalone logo-hash regression also passed. Exam deletion now flushes dependent mappings before deleting the exam; isolated fixtures clean audit/session rows in dependency order.
- Bridge synthetic tests: 2 passed; PHP 8.2 syntax lint passed for both bridge copies.
- Recorded 52-page cold/repeat pass and 100 navigation attempts: available, with errors/exclusions retained. Matched v26 backend browser validation and validated useful-content readiness remain incomplete.
- All 52 baseline/after rows are present in CSV, JSON, HTML, SVG and PNG. TTFB, cold/repeat time and transfer summaries are exported. Full-navigation useful-content timing remains null because it was not collected. All 18 synthetic authenticated endpoint reads returned HTTP 200.

## Deployment requirement

The authorized live bridge fix is already applied. Diagnostics identified MySQL connection errno 2002 / HY000 using localhost. The bridge now uses TCP loopback and bounded connection-establishment retries. Submitted or queued writes are never replayed. The final retest contains 20 Create exam navigations with zero recorded HTTP errors; it verifies signed-in navigation, not completed exam creation or useful-content readiness. Through 18:34 UTC the academic error log had no entries after bridge modification at 18:06:35 UTC.

The v26 frontend and Python backend/worker still require coordinated, explicitly authorized deployment. No such deployment or restart was performed in this continuation.

## Audit completion review

Verified continuation backup: E:/OMR Software/speed-audit-completion-backup-20261222-1828 (11 existing report/note files, SHA-256 verified before edits).

The full pass recorded eight live Create exam 503 responses, 153 local branding 404s, five local signed-out branding 401s, and three local Students-preview 404s. No separate network request failures were recorded. Existing local backend 2026.025 lacks new v26 endpoints. These observations are flagged and do not establish successful gains. Four in-app Studio observations remained loading; 49 navigation attempts had unavailable links. Teacher preview is a selection frame.

The pre-fix full audit is retained. Live rollback copies are under domains/academic.jeeneetprep.in/academic-deploy-backups/503-fix-20261222/, outside public_html. Sanitized retest summary: docs/website-speed-audit/implementation/post-fix-503-check.json.

Remaining: matched isolated v26 browser run, reliable frame-ready navigation measurements, actual useful-content timing and post-deployment validation if authorized. Source changes remain uncommitted.

Continuation regression checks: bridge/test_connection.py executes the production connection function with an isolated fake mysqli class (no network/credentials). Host mapping, retry success, four-attempt bound and nonretryable errors are covered. Together with relay synthetic tests: 6 passed. PHP lint passed for both copies. Report validation checked all 52 paired groups/three samples, explicit HTTP failure flags, 104 CSV rows, SVG XML and PNG integrity. Log: E:/OMR Software/speed-audit-completion-backup-20261222-1828/bridge-final.log. Existing frontend/backend suite results above were verified from saved logs, not rerun for these documentation/test-only edits.
