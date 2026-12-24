# Development workspace

The consolidated workspace is E:/OMR Software/omr-scanner.

Baseline: v2026.024 with the Academic Suite improvements merged on top.
Next planned release: v26. Release metadata is 26 for the owner-requested local v26 preview on port 5183; this is not a published release.

Question Bank, AI editor, and Check Changes work are included in this v26 implementation.
Existing PDF layout lab, online tagging, collector, packaging tools, and local data pointers are retained.
Private academic configuration, credentials, datasets, backups, and old compiled frontend output were not imported.
Start-Academic.ps1 requires a separately provisioned private-config.json; this source consolidation does not reconfigure the running website or installed desktop.

Source history: v2026.024 tag imported from deployment-review/omr-app-release.
Academic overlay: academic-suite source folder.
Pre-merge source backup: E:\OMR Software\merge-backup-20261222-111031

Use frontend/npm run build and the backend test suite before a release.

Code/database audit (22 December 2026): see docs/Code-Audit.md for implemented correctness, query, startup-structure, and frontend-loading improvements, measured before/after results, and remaining findings. Schema inventory and read-only local database checks are in docs/Code-Audit-Database.json. Scoped verified pre-edit source backup: E:/OMR Software/code-audit-backup-20261222-124802. Audit changes remain uncommitted; installed and hosted copies and their data were not updated.

Audit validation: full backend 699 passed, 2 skipped; frontend production build and 88 tests passed; PDF layout lab 19 tests passed; online tagging 6 tests passed. Main frontend bundle reduced from 616.36 KB to 284.72 KB. Configured local SQLite integrity check passed with no foreign-key violations.

Website loading-speed audit: docs/website-speed-audit/index.html and CSV/JSON/PNG compare 52 page types across live website and local production frontend preview, three runs each (312 total). See its README for deployment/version differences, method, request errors and exclusions. Student-only portal excluded at owner request. Audit only; no deployment or dataset changes. Local report: http://127.0.0.1:5184 while its report server is running.

Loading/reliability implementation: docs/Loading-Reliability-Implementation.md. Verified source backup: E:/OMR Software/speed-implementation-backup-20261222-193529. Shared account-scoped GET cache, versioned branding/ETags, bounded directory and exam previews, deferred/combined profile reads, progressive template loading, and relay diagnostics are local changes. Backend: 719 passed, 2 skipped; frontend: 96 passed; production build passed; PHP lint and two bridge tests passed. Recorded browser audit: 312 full observations across 52 page types plus 100 navigation attempts, with failures/exclusions preserved in docs/website-speed-audit/implementation. The local browser used an old 2026.025 backend, causing branding and Students endpoint errors; matched v26 browser validation remains incomplete. The separately authorized live PHP bridge TCP fix is deployed; 20 final Create exam visits recorded no HTTP errors. v26 frontend/backend, installed software and datasets were not deployed/restarted/updated. Manifests remain 26.

Validation complete: frontend production build passed; 88 frontend tests passed; full backend suite: 692 passed, 2 skipped.

Audit completion review: verified report/note backup E:/OMR Software/speed-audit-completion-backup-20261222-1828. Corrected stale pending-audit notes, HTTP/frame flags and TTFB/transfer exports. Changes remain uncommitted; overall performance validation remains incomplete until matched browser checks succeed.

Owner-authorized Git publication: source snapshot prepared on codex/v26-staging, preserving main and local generated report/data artifacts. Public-safe source selection excludes private configuration, datasets, operations README, detailed browser records and generated samples. Fresh checks: backend 719 passed/2 skipped, frontend 96 passed and production build passed, bridge 6 passed, PHP lint passed. See docs/Git-v26-Handoff.md. This is a Git source snapshot; no production/installed software deployment is included.

Frontend dependency security follow-up (24 December 2026): patched React Router/DOM to locked 7.18.8, Vite 6.4.6, semver 6.3.2 and source-map-js 1.3.0; router transitive set-cookie-parser refreshed to 2.7.3. Direct minimums raised without major-version upgrades. Fresh npm ci, full and production-only npm audits (zero reported vulnerabilities), production build/TypeScript, npm dependency-tree check and all 96 frontend tests passed locally. Logs and pre-edit lockfiles: E:/OMR Software/dependency-fix-20261224T074728. VPS Linux rebuild and browser checks remain required; no live deployment performed.
