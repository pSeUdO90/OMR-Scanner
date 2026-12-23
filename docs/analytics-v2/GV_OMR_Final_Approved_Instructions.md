# GV OMR Analytics 2.0 — Final approved implementation instructions

Read this file, GV_OMR_Analytics_2_Final_Cursor.md and GV_Student_Analytics_Topic_Guidance.pdf together. This file supersedes conflicting earlier requirements; the PDF is the authoritative visual reference. Implement working software, not just a plan. Inspect the existing feature/analytics-v2 branch and preserve existing functionality. Work locally with a separate test database; do not deploy online until explicit user approval of tested results.

## Technology
Use ReportLab Open Source (not PLUS), pypdf, pypdfium2, Pillow, Pytest, existing FastAPI/React/database, and optional Ollama. Pin dependencies and redistributable embedded fonts. No mandatory paid API. Use native PDF text and vector graphics, not screenshots or browser printing.

## Report design
Register Student Report Template V1.0. Match the reference colours, typography, margins, column widths, headings, spacing, cards, score alignment, footer and visual distribution. No font stretching. Single-test student report exactly two A4 portrait pages; cumulative student reports dynamic; administrative reports maximum eight pages. Remove Question Performance Map.

Page 1: compact student header, subject breakdown with unbroken headings and numbers, aligned score fraction and percentage, examination indicators, subject marks recovery cards in priority order, strengths to keep and consolidate (regular topic text, bold figures), counselling priorities, personalised revision plan, mathematical score scenarios and next comparable test targets. Avoid redundant charts. Explicitly label skipped/wrong recovery amounts as marks, not counts.

Page 2: full-width tables for common, skip-only and wrong-only topics; columns Topic/Chapter, Question References, Guidance, Gap (Marks). Use concise topic-specific instructions with action labels Consolidate (teal), Revise (mustard), Correct (muted red), Teacher Support (muted purple), Timed Practice (slate blue). Preserve hierarchy and question IDs. Do not diagnose reasoning or confidence from OMR alone.

## Academic intelligence
Separate deterministic calculations, intervention rules, approved guidance library, optional AI providers, validation and rendering. AI never calculates official marks or renders PDFs. Support rule-only mode, approved library, local Ollama (initial test qwen3.5:4b), manual ChatGPT export/import, optional OpenAI and Gemini APIs. Configure timeouts, bounded retries, caching and offline fallback. Benchmark models before production selection.

Build persistent versioned guidance at subject/chapter/topic/subtopic/question level, with intervention type, source, approval status, timestamps and provider/model. Generate only missing entries; reuse approved guidance. Use accuracy, coverage, response categories, validated peer patterns, teacher difficulty, comparable history and verified question content when available. Keep detailed peer statistics out of ordinary student reports by default. Distinguish topic guidance from question-specific analysis.

Under Analytics add AI Configuration, Guidance Library, Pending Guidance, Export/Import, Teacher Review, Processing Queue, Usage Statistics and Model Testing. Support provider/model/server configuration, request limits, caching, approval, fallback and length controls. Keep API credentials server-side and out of logs and GitHub.

Manual ChatGPT workflow: export missing topics as structured JSON without student identifiers, generate ready-to-use prompt, import and schema-validate JSON, detect duplicates, allow teacher editing/approval, persist approved entries and reuse. Do not automate the ChatGPT website or extract session tokens. Unapproved AI content must not enter published reports.

## Deterministic rendering and overflow
Central design tokens for fonts, colours, dimensions, margins, widths, heights, spacing, charts and headers/footers. Measure actual text dimensions and wrap within bounds; do not rely on character count alone. Use same backend renderer for individual, bulk, web and future Android reports. Show all topics when possible; use concise variants, then priority selection with explicit omitted counts and full details in student profile. Provide enrichment for perfect scores and safe fallbacks for missing data. Never silently omit data or shrink below approved readable font sizes.

Analytics > Report Templates: locked approved versions, history, preview, validation, bulk test and rollback; administrator-only activation. Ordinary settings must not change locked design.

## Validation and golden master
Before publication verify PDF structure, page count and A4 size, identity, scores, totals, recovery, question references, fonts embedded, no stretching, overlap, clipping, out-of-bounds text, blank pages or confidential information leakage. Use measured layout checks and rendered regression tests; compact fallback then flag failure rather than publish. Create synthetic/anonymised golden fixture, compare rendered images, text positions, fonts, colours, alignment, spacing and numerical content with documented tolerances. Do not commit identifiable reference PDFs to public GitHub. Different content cannot be pixel-identical; enforce consistent design rules.

## Testing and release gate
Test perfect/zero/negative scores, all skipped/all wrong, long names/topics, 50+ gap topics, missing mappings/peers/history, grace/invalid responses, different marking schemes, Ollama unavailable/timeout/invalid response, duplicate imports, unapproved guidance, settings overrides, permissions, migrations and rollback, 100 concurrent requests and 500-report bulk generation. Verify existing scanning, scoring and publishing remain unaffected. Record actual results, timings and failures; do not claim unrun tests passed.

Sequence: inspect existing code; complete analytics; implement renderer, library, export/import, Ollama, review, overflow, validation and golden tests; run backend/frontend builds and tests; generate and visually inspect student/admin samples; run bulk tests; present working local software and reports for approval. Keep production unchanged. No production release until explicit approval. Maintain checklist, changed files and test evidence. Ask only for genuine blockers or irreversible production operations.

Completion requires working code, successful builds, migrations, tests, correct calculations and formatting, fallback, import/export, bulk generation, no critical regressions and local user approval.

The analytics engine calculates. The AI recommends. The PDF engine renders. The validation engine verifies.
