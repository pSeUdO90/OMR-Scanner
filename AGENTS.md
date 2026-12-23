# OMR project instructions

These instructions capture the owner's established preferences and the current project handoff. Follow newer explicit user instructions when they change scope or preferences. Treat version numbers and past test results below as historical context; verify current files before making claims.

## Workspace and continuity

- The authoritative development workspace is E:/OMR Software/omr-scanner. Verify the working directory at the start of a new chat and use this directory explicitly for commands.
- Read WORKSPACE.md, docs/Workspace-Consolidation.md, and relevant release notes before continuing related work. Read README-ACADEMIC.md for the academic deployment context.
- Preserve existing modified and untracked files. Inspect Git status before editing. Do not reset, clean, discard, or overwrite unrelated work.
- Continue from the existing state. Do not repeat the consolidation or re-import old copies unless requested.
- Do not assume a project display name or saved source-folder setting changed an existing chat's working directory.

## Current release baseline

- The consolidated baseline is v2026.024 plus Academic Suite improvements. The next planned release is v26.
- Keep release metadata at v2026.024 until the next release is ready, validated, and the owner instructs a version change. Keep release.json and frontend/public/academic-release.json consistent.
- The unfinished v26 Question Bank, AI editor, and synchronization Check Changes work was explicitly excluded. Do not import or enable it without the owner's instruction.
- Preserve the PDF layout editor source, standalone online-tagging and syllabus-collector tools, packaging tools, and local runtime/data pointers.
- Existing source changes are uncommitted. Do not commit, push, tag, publish an installer, deploy a website, or update an installed application without the owner's instruction. An explicit request authorizing one of these actions is sufficient; do not ask again unnecessarily.

## Data and deployment

- Preserve private configuration, credentials, accounts, databases, media, and school data. Do not expose them in output, source control, public files, or release packages.
- Source, the installed desktop application, and the academic website are separate locations. Editing this workspace does not authorize modifying the running deployment or installed application.
- Desktop and academic website datasets are independent. Never replace or merge live datasets as a side effect of code changes. Use the reviewed synchronization workflow when explicitly requested.
- Start-Academic.ps1 requires separately provisioned private-config.json. Do not copy old deployment secrets into this source checkout.
- Before a broad merge or bulk replacement, make a verified backup outside the source folder and record its location. Avoid copying runtime data into source backups unnecessarily.
- Consolidation backup: E:/OMR Software/merge-backup-20261222-111031. It preserves original source, pending excluded v26 work, merge manifests, and validation logs. Preserve it.

## Working style and communication

- Treat action requests as instructions to do the work. Complete authorized, reversible work without unnecessary permission questions.
- Ask concise questions when a material scope decision is genuinely unclear. Continue independent work while waiting when useful.
- Give concise progress updates during longer tasks. State what is complete, what remains, and any blocker. Do not call work ready while required validation is still running or failing.
- Use plain language and lead with the result. Reference concrete files and evidence. Distinguish verified facts from assumptions and static review from runtime validation.
- The owner requested a local progress webpage on port 5184 for the consolidation. For future long-running work, maintain or reuse that progress page when requested or useful. Check the current listener first; do not stop or replace an unrelated service. Clearly label completed, running, skipped, and failed checks.
- Prefer clickable absolute file links and direct local webpage links in handoffs.

## Validation and completion

- Run checks appropriate to the actual change. Do not repeat full suites solely because a new chat started or because historical results are listed here.
- Before a release, run the frontend production build and relevant frontend/backend tests. Fix actual failures; do not weaken safety rules or hide failures to obtain a pass.
- Frontend commands, from frontend/: npm.cmd run build and npm.cmd test. The build includes TypeScript checking.
- Backend tests use isolated storage configured by backend/tests/conftest.py. From the repository root, use .venv/Scripts/python.exe -m pytest -q backend. If Windows temporary-folder permissions fail, pass --basetemp with a new, dedicated test directory; pytest can clear that directory, so never point it at valuable files.
- Install dependencies from the project's declared requirements and lockfiles when needed. Do not upgrade unrelated dependencies opportunistically.
- Last consolidation validation: frontend build passed, 88 frontend tests passed, backend 692 passed and 2 skipped. These results apply to that consolidation, not automatically to subsequent changes. Logs: the consolidation backup's backend-final.log and consolidation-summary.json.
- At completion, state what changed, what was checked, material limitations, and whether changes remain uncommitted. Keep workspace/release notes current when the project state changes.
