# Old exams and student marks

Open Exams → Old exams & marks. Enter Old Test ID, exam name, past exam date, type and maximum marks. Optional fields record the tested syllabus/chapters and comparison group. No OMR layout or scans are needed for old exams.

Download the Excel template, fill its Data sheet, and upload Excel (.xlsx) or UTF-8 CSV. Preview student matches, correct all reported errors, then Confirm import.

## File columns

| Column | Required | Meaning |
|---|---|---|
| Roll No | Yes | Exact current student roll. Format as text to preserve leading zeros. |
| Student name | No, recommended | Must match that current student when supplied; spelling mismatches block import. |
| Score | Yes | Overall test score, repeated unchanged on every subject row for the student. |
| Subject | No | Subject name when providing subject detail. |
| Subject score | With Subject | Marks obtained in this subject. |
| Subject max | With Subject | Maximum marks for this subject. |
| Syllabus | No | Tested chapters/topics for this subject or test. Falls back to the exam syllabus notes above. |

For totals only, use one row per student. For subject marks, repeat Roll No, Student name and overall Score on one row per subject. Do not add a separate total-only row. Subject maxima must not exceed the exam maximum; when subjects cover the full maximum, their marks must add up to the overall Score. Negative marks are supported; scores cannot exceed maxima.

One upload covers one old exam, up to 500 rows / 2 MB. Use actual values, not formulas. Reuse the same Old Test ID for this exam in later uploads. Exact repeats are skipped; changed marks need explicit replacement approval. Unknown rolls never create students or guess matches. If the student's old roll differs, use the current registered roll after checking the identity.

Imported tests appear in each existing student's Previous tests & imported marks and performance report. They do not overwrite OMR results or change OMR ranks. Summary marks support score trends; they cannot prove answer accuracy, attempts or topic mastery.

Local version remains 2026.015 until publication of a new online release.
