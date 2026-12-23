# Website loading-speed audit

Open index.html, or use http://127.0.0.1:5184 while the local report server is running.

The chart compares the live academic website with a local production frontend preview. It measures desktop Chrome at 1440×1000 without network/CPU throttling. Each screen has three sequential full-navigation runs: browser cache cleared for the first, then two repeat runs. The table includes median settled time, first-run time, first visible content (FCP), and largest visible content (LCP). CSV/JSON also include repeat-run medians and additional detail.

“Settled” includes a 650 ms request-quiet check and a short top-page DOM-quiet check. It is an observation metric, not a guarantee that every possible interactive action is usable. All frame requests participate in the request counter, but frame painting is not included in top-page LCP. Parent-page resource byte counts also omit frame resource bytes.

The local frontend serves frontend/dist and forwards normal API calls to the existing local service. It does not start the source checkout's backend or modify a deployment. Live and existing local service report 2026.025; source metadata reports 25. Results therefore compare hosting/relay paths and frontend builds, rather than isolating one code change. Hardware, connection, page data, cache behavior, and background activity affect the results.

## Findings

- Live pages often paint their shell in a fraction of a second, then spend several seconds waiting for data and shared branding requests.
- The live connection path returns intermittent HTTP 503 responses on Create exam and Exam templates. Error runs are flagged rather than ranked as successful loads.
- General settings makes repeated institution-logo requests during one navigation. Several logo requests take over a second live; this shared dependency is a candidate for caching and request deduplication.
- Embedded Studio screens are among the slower local screens. They load another document and its own data in addition to the outer application shell. Teacher dashboard preview shows a short selection/empty state rather than a real teacher's populated dashboard; its timings do not establish teacher-account performance.
- The combined student profile performs multiple report/data requests; its live measurements vary substantially. Investigate its request waterfall and duplicate reads before changing algorithms based only on total time.
- Some live page runs vary widely, including large spikes on analytics screens. Three samples expose variation but cannot establish a reliable production p95.

## Coverage and exclusions

The main pass covers 43 signed-in screens in both versions, plus public sign-in. Additional representative record-dependent page types are listed in the final table. Public sign-in uses a separate signed-out context. Main-screen measurements use normal administrator login supplied interactively by the owner.

Final coverage: 52 paired page types, 312 measurements, three samples per page and version. Representative detail pages include exam details, exam evaluation tab, results, student profile, saved layout details, student/admin report previews, and an individual scorecard. Median across page medians: live 3.473 seconds; local 1.595 seconds. This is a summary across different screens, not a user-session average.

Validation: all 52 chart/table rows rendered, filtering returned the expected page, no report-page script error was observed, CSV contained all 52 rows, and every paired result had three samples. Two page types returned live HTTP 503 errors: Create exam and Exam templates. Full numeric results preserve first/repeat variation and error flags.

The student-only portal is untested at the owner's request. Teacher screens use administrator preview; a separately signed-in teacher role is not measured. Every student/exam instance is not separately measured. Saved Studio/PDF editor instances without available saved links, bulk print, PDF generation, uploads, imports, scanner actions, saves, reset actions, and sync transfers are not exercised. No mobile or simulated slow-network comparison is included. Viewing a factory-reset screen measures the screen only; no reset action was submitted.

The report contains route identifiers for representative pages but no student names, passwords, session tokens, or raw API response bodies. Test tooling and its browser profile are outside the repository at E:/OMR Software/website-speed-audit-tools. Keep the profile private; it contains the test browser's normal signed-in session.

## Deliverables

- index.html: searchable complete chart and table.
- page-speed-chart.png: full-size static chart.
- page-speed-results.csv: spreadsheet-compatible measurement table.
- page-speed-results.json: numeric results, first/repeat summaries, error flags, frame observations, methodology and exclusions.

These are audit outputs only. No application source fix, deployment, installation, or release change was performed for this task. Files remain uncommitted.

## Follow-up comparison and live connection repair

Original artifacts remain the baseline. The recorded follow-up in implementation/index.html and implementation/README.md contains 52 page types, 312 full observations and 100 in-app navigation attempts, including failures/exclusions. Source manifests are v26; the comparison still used the existing 2026.025 backend. Local branding and Students-preview failures prevent a clean matched-source claim. A separately authorized live bridge TCP connection fix was applied after that pass; the final 20 Create exam checks recorded zero HTTP errors. See implementation/post-fix-503-check.json. The source frontend/backend were not deployed. Changes remain uncommitted.
