# Measured loading comparison — 22 December 2026

The comparison artifacts now contain the completed recorded pass: 52 page types, 312 full-navigation observations (52 × two environments × three), plus 100 attempted in-application navigations. Six full-navigation observations are explicitly excluded Question Bank entries, so 312 is not a count of successful page loads. The original baseline is preserved one directory above.

## Environment and method

Desktop Chrome, 1440×1000, no CPU/network throttling; first browser-cache-cleared visit plus two repeat full visits; 650 ms network quiet and 450 ms top-document DOM quiet. The after harness ran headless; the earlier baseline included visible Chrome, so conditions are not identical. The local v26 frontend on 5183 forwards the existing 2026.025 backend on 5185. The live frontend/backend remain 2026.025. These observations do not isolate deployed source performance gains.

JSON retains each sample with FCP, LCP, TTFB, settled time, request counts, transferred bytes, errors and frame state. CSV includes cold and repeat times, TTFB and transfer summaries. Parent Performance API bytes omit iframe resources; LCP excludes frame paint. Full-navigation useful-content readiness was not collected and remains null. Navigation useful_ms is an unvalidated early-visible heuristic that may include prior-route content. Do not call it useful readiness.

## Errors and incomplete observations

- Live Create exam returned eight HTTP 503 responses in its first run. Those pre-fix observations remain in the comparison. No full-pass request failures were recorded separately from HTTP responses.
- Local signed-in visits returned 153 branding-metadata 404s; Students also returned three workspace-preview/students 404s. The signed-out local visits returned five branding-metadata 401s. The new frontend is paired with an older backend; these are flagged failures, not clean fast loads.
- Teacher dashboard preview has a 164-character selection frame in all six observations, not a populated teacher dashboard.
- In-app navigation: live 23 loaded, 24 links unavailable, three incomplete frames; local 23 loaded, 25 links unavailable, one loaded_with_errors and one incomplete frame. Loading frames were observed on live Studio overview, allocations and timings, and local timings. Their short settled times are not completed Studio loads.
- Question Bank has six excluded observations. Student-only portal remains excluded. Unavailable links and excluded pages are retained, not assigned invented times.
- Initial local connection-refused attempts are preserved in external measurements.jsonl.first-attempt, separate from the replacement pass.

## Separate live 503 fix and retest

The authorized live bridge update maps configured MySQL localhost to TCP loopback 127.0.0.1. Diagnostics before the fix recorded errno 2002, SQLSTATE HY000. Connection establishment alone retries errno 2002/1040, at most four attempts with 100/200/400 ms waits. Submitted or queued writes are never replayed. Source bridge copies match the live logic.

The final check503.log contains all 20 Create exam runs with zero recorded HTTP errors; 503-check-results.json is empty. This check verifies navigation and signed-in sidebar presence, not completed exam creation or validated useful-content readiness. It does not overwrite the pre-fix audit samples. Hosting PHP lint passed; at 18:34 UTC the last academic error-log entry remained 18:06:24 UTC, before bridge modification at 18:06:35 UTC. No later logged database exception was observed in that window.

Live rollback files: domains/academic.jeeneetprep.in/academic-deploy-backups/503-fix-20261222/academic-rpc.before.php and academic-rpc.pre-tcp-fix.php, outside public_html. The updated v26 frontend/backend have not been deployed.

## Synthetic endpoint check

backend-benchmark.json uses isolated synthetic storage outside the repository: 120 students, 12 exams, 1,440 evaluated sheets, three reads per endpoint. All 18 reads returned 200. Medians: branding metadata 11.8 ms, overview 12.9 ms, bounded exams 31.0 ms, bounded students 17.9 ms, full exams 25.3 ms, full students 13.4 ms. Answer-level evidence was not populated; this does not establish report correctness or populated report performance. These are current-source checks, not a before/after backend speed comparison.

## Files and remaining validation

index.html, before-after.json, before-after.csv, before-after.png and before-after.svg include all 52 page types. build_measured_report.py regenerates them from the private external harness results; no browser profile, credentials or raw academic response bodies are copied here. post-fix-503-check.json preserves the sanitized retest summary.

Required before an overall performance-ready claim: benchmark a matched v26 frontend/backend with isolated representative data; finish actual Studio navigation readiness and missing links; collect validated useful-content timing; remeasure any approved deployment. The mixed-version local browser pass is not a clean validation of the new source. Changes remain uncommitted.
