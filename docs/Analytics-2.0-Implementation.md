# Analytics 2.0 — Implementation status (feature branch `cursor/analytics-2-0`)

Implements the approved GV OMR Analytics 2.0 specification against the live FastAPI/Vite tree. **Not deployed to production.** No production migration without separate owner approval.

## Delivered

| Area | Status |
|---|---|
| Pure calculation rules + defaults | Done (`backend/app/analytics/`) |
| Versioned settings API + UI tabs | Done (`/api/analytics/settings`, `/analytics/settings`) |
| Shared snapshot service (student/admin serializers) | Done |
| Analytics navigation; Reports moved under Analytics | Done (`/analytics`, `/reports` → `/analytics/reports`) |
| Student single-test print report (2 pages) | Done (print CSS / Save as PDF) |
| Admin diagnostic print report (≤8 pages, no question map) | Done |
| Feature flag / enable toggle | Done (`general.feature_flag`, `general.enabled`) |
| Scorecard → Learning Report link | Done |
| Unit tests (fixture rates, gaps, flags, settings) | Done (`test_analytics_rules.py`) |

## Intentionally deferred (next phases)

- Full intervention CRUD, counsellor reason capture, score simulator persistence
- Cumulative multi-exam PDF with dynamic pagination beyond placeholders
- Chapter heatmap vector charts, bulk PDF job queue, immutable report snapshots
- Hosted/Android clients and external unauthenticated access controls
- Weighted priority activation (flag present, default off until calibrated)
- ReportLab binary PDF packaging (current path matches existing browser Print/Save PDF)

## How to try

1. Restart the API so `analytics_settings_versions` is created via `create_all`.
2. Open **Analytics** in the nav (or `/analytics`).
3. From a published scorecard, use **Learning Report**, or **Generate Diagnostic** with exam/sheet IDs.
4. Print / Save PDF — student layout is two A4 pages; admin is multi-section within eight.

## Tests run

- `pytest backend/tests/test_analytics_rules.py backend/tests/test_student_scorecards.py` — passed
- `npm run typecheck` — passed
- `npm run build` — passed
