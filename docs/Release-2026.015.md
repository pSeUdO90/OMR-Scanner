# OMR Software v2026.015

This is the cumulative change list against the v2026.011 Git tag. It includes the v2026.012–v2026.014 development milestones and the subsequent changes in the workspace.

## Scanning, grading and results

- Uploads show a transfer percentage followed by a processing status. Sheet evaluation and retries show live completed/total counts; alignment, ADF capture and score updates also display progress.
- **IIT-JEE ADV** supports section ranges for single-correct, multiple-correct, numerical and matching-list questions. Includes 2026 Paper 1 (48 questions) and Paper 2 (54 questions) presets, with 180 marks per paper. Multiple-correct questions support exact-set and partial credit, with the wrong-choice penalty configurable by section.
- Multiple-correct sections read more than one bubble. Numerical keys accept an exact value or inclusive range; handwritten responses are entered or confirmed blank in Scan Review. Partial credit is shown separately in results, Excel exports, scorecards and learning reports.
- Exam details include inline **Results** and **Evaluation** tabs, a selected-layout badge, and subject-by-subject collapsible question review. Existing standard marking and RWL workflows remain available.

## Student reports and old exam marks

- **Report & SWOT** adds evidence-based strengths and practice priorities, syllabus coverage, comparable-test trends, and staff review with a saved baseline. The parent summary can be printed; profile Excel exports include historical test and report review details.
- **Previous tests** supports manual entry and CSV/XLSX imports per student. **Old exams & marks** imports one exam across multiple students by exact current roll number. Both support preview, optional subject marks and syllabus notes, and confirmation before replacing changed entries. Historical scores stay separate from scanned OMR results, ranks and question-level accuracy.

## Exam setup and syllabus

- New exams require an active syllabus. The selection carries into question mapping and reusable exam templates; existing exams without a syllabus remain supported.
- **Standard NEET** and **Standard JEE Mains** apply the school's 180- and 60-question layouts, respectively, and prefill duration, standard marking and subject ranges when the required finalized layout and subjects exist.
- The **Syllabus library** and **Syllabus mapping** have separate pages. The library supports renaming, search and archive controls. Its filters stay visible below the concept editor. Subject order is Physics, Chemistry, Botany, Zoology for NEET, and Physics, Chemistry, Mathematics for IIT-JEE. Other subjects sort alphabetically; chapters within each subject sort by class, then unit. Combined-sheet Excel imports preserve class, branch and unit context.
- Syllabus imports preserve plain-text inequalities such as `AM >= GM >= HM inequality and weighted AM-GM`. Actual Excel formula cells are still rejected.
- Use **Edit** on a chapter row to change its Class, Unit or Branch. Topics and subtopics inherit the updated values. Existing question tags and exam associations stay linked to the same syllabus entries.
- The separate [Syllabus Collector](../syllabus-collector/README.md) provides a form for collecting topic and subtopic suggestions. Its offline, LAN and Apps Script workflows are separate from exam question tagging.

## Teachers and online question tagging

- Teacher profiles include subject, email, phone and class/section assignments. Admins can create or link a subject-scoped login and reset its password. The email is the username; the saved phone number is the temporary initial/reset password, which the teacher must change at sign-in.
- Admins can allot exams to teachers by subject. Evaluation shows each allotted teacher's tagging counts and completion status. **Sync Tagging** sends the exam catalog, allotments and syllabus hierarchy to the separate [Hostinger tagging site](Online-Tagging.md).
- The Hostinger PHP site stores exam tags in private files. It does not need Google Sheets for exam tagging. Student records, marks, scans, answer keys and local login records are not sent in the catalog. Sync does not merge or copy databases between computers, and collected tags are not automatically imported into local mappings.

## Hosting and Windows

- The Windows **Check for Updates** popup shows what changed in each offered version before installation. **Settings → Update History** shows the detailed notes and revision history inside the app, even offline.
- The [Linux hosting setup](../hosting/README.md) adds Docker Compose and Caddy HTTPS for one VPS, with persistent storage, copied-data migration, server authorisation and backup tools. This runs the full application; the Hostinger PHP site above runs the tagging form only.
- On Windows, if LAN hosting is configured but there is no available Private-network IPv4 address, OMR starts on localhost without changing Windows network settings. Restart on a Private network to restore LAN access.

See the [Windows update channel](https://github.com/pSeUdO90/omr-software-releases/releases) for published packages.
