# OMR Software v2026.020

## Analytics 2.0

- **Analytics** is in the main menu. The existing Reports page is under Analytics, and `/reports` still opens it.
- A published exam can produce two static PDFs from the same calculations:
  - **Student** learning report, exactly two A4 pages.
  - **Administrative** diagnostic report, at most eight A4 pages.
- Page 1 shows the official score, accuracy, attempt rate, subject bars, marks still available, strengths, and recovery by subject.
- Page 2 shows skip-only, wrong-only, and combined topics, priority cards, and static score scenarios. These scenarios do not predict the next score.
- The question performance map is not included. Topics that do not fit are counted, and the full list stays in the student profile.
- Students do not receive peer response counts, confidential notes, or score discrepancies. Internal rank is labelled internal, and only when that exam type allows it.
- Settings, interventions, diagnoses, and targets are stored separately from published marks.

## Upgrade

Install the software update on the main GVOMR computer. Browsers using it over LAN do not need a separate installation. Existing database, scans, and published results are kept. New analytics tables are created empty when this version starts.
