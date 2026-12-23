# v26 Git staging handoff

This source snapshot is prepared for owner-authorized publication to the existing public repository on branch `codex/v26-staging`. It is a development/staging snapshot, not an installer release or a production deployment. Release manifests remain at version `26`.

## Contents and exclusions

Includes the consolidated OMR and Academic Suite source, authorized Question Bank/AI editor/Check Changes implementation, analytics/database corrections, loading/reliability changes, regression tests and the active embedded Studio runtime.

Private runtime configuration, credentials, activation files, databases, uploads, school syllabus spreadsheets, generated report samples, detailed live browser observations and local test logs are excluded from this commit. Existing tracked anonymous report samples retain their prior committed versions; local modified copies remain untouched. The repository is public.

## Staging checkout

After this branch is pushed, fetch it into the clean VPS checkout and switch to `codex/v26-staging`. Inspect the reported commit before installing dependencies. The old default branch does not contain this snapshot. Do not start the application against live school storage.

Linux compatibility, dependency installation, license provisioning, private storage, service configuration and matched v26 browser-speed measurements remain staging work. Do not bypass licensing or authentication. DNS, live data, installed desktop software and the existing website are unchanged by this Git push. The previously authorized live PHP bridge repair is documented separately.

## Validation

Fresh frontend production build and complete frontend suite (96 tests) passed before publication. Full backend and bridge results are recorded below when complete. Validation logs are outside the repository in `E:/OMR Software/git-v26-push-20261223T030441`. Browser audit limitations remain documented in docs/Loading-Reliability-Implementation.md.

Final checks: backend 719 passed, 2 skipped; frontend 96 passed; frontend production build/TypeScript passed; bridge 6 passed; both PHP copies passed syntax checks. One existing Starlette/AnyIO deprecation warning remains. Source whitespace check passed. Fresh backend run used isolated temporary storage outside the repository.
