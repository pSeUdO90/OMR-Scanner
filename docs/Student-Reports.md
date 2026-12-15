# Student learning reports and historical marks

Open **Master → Students → student → Combined performance**.

## Report & SWOT

The report shows accepted OMR results, a comparable-test chart, mapping coverage,
confidence/evidence labels, a syllabus heatmap and next revision priorities.
Strengths and practice needs require at least ten valid **direct** answers across
three tests. Practice needs also require wrong answers in at least two tests.
Linked-concept answers, untested topics and topics recorded as not taught do not
establish a direct concept weakness. Invalid responses remain separate from
valid-answer accuracy. Partial-credit answers are not counted as fully correct.
Grace/cancelled questions keep their official score treatment but are excluded
from learning evidence. OMR cannot establish guessing, carelessness or time spent.

Staff with **Students: Edit** can edit or exclude generated observations, add a
parent note, and **Save teacher review & baseline**. The report records the
reviewer's name and date. Changed marks, mappings, learning evidence or imported
tests require a fresh review. Reviews are scoped to the selected filters.
“Since your last reviewed report” counts new tests, changed results and newly
completed revision tasks; it does not claim that revision caused improvement.

**Print parent summary** prints a concise snapshot: one observation from each
SWOT category, up to three priorities and six recent tests. Long notes are
abbreviated explicitly; the complete note and supporting evidence remain in the
app. Use the existing Question review and Revision plan tabs for practice,
confirmed error reasons, completion and retest follow-up.

## Previous tests

Use **Add one previous test without a file**, or download the Excel template and
upload a CSV/XLSX file. The student is selected by the open profile; importing
never creates accounts or matches students by approximate names.

Required columns:

| Column | Value |
| --- | --- |
| Test ID | Stable identifier from the old records, e.g. `OLD-001` |
| Test name | Human-readable name |
| Date | Actual test date, `YYYY-MM-DD` |
| Exam type | Test type; use consistent labels |
| Score | Net marks obtained; negative marks are allowed |
| Max score | Positive maximum for that exact paper |

Optional columns: **Subject**, **Subject score**, **Subject max**, **Syllabus**,
**Comparison group**. Repeat the Test ID and identical overall details for each
subject row. Complete subject totals must add up to the overall marks. Syllabus
notes can contain chapters/topics even when a detailed question paper is absent.

Limits: 2 MB and 500 rows per file. Replace spreadsheet formulas with values.
Preview the changes, then confirm the import. Identical reimports are unchanged;
different marks for an existing Test ID require explicit replacement approval.
A stale preview is rejected. All validation finishes before any test is changed.
Manual additions cannot overwrite an existing imported test. Staff with Students:
Delete may remove an imported test after confirmation; OMR results are unaffected.

**Export profile XLSX** includes Historical tests, Historical subjects, SWOT observations and Report review worksheets, alongside the original OMR analysis. Imported marks remain labelled separately.

Imported tests appear in the source-labelled report timeline and show subject
marks and syllabus details under Previous tests. Historical trend groups require
matching supplied comparison labels, test types, maxima and syllabus notes. Six
tests are needed for a three-versus-three change. Difficulty is not equated.
Historical free-text syllabi are excluded when a structured curriculum filter is
selected; free text does not establish curriculum membership.

Imported **totals** never create OMR sheets, answer keys, ranks or question
responses. They do not contribute to question accuracy, attempt rate or topic
mastery. Official peer comparisons continue to use accepted OMR results in the
same actual paper. These are school comparisons, not national percentiles.

## Data and deployment

Two additive tables store imported tests and report reviews. Existing exams,
users, settings, syllabus entries and scores are not rewritten. The work and
installed databases remain separate. These features are included in [v2026.015](Release-2026.015.md);
publishing or installing that version is a separate action.
