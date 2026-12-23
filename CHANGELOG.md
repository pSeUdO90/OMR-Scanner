# Workspace consolidation (unreleased)

- Consolidated v2026.024 and Academic Suite source in E:/OMR Software/omr-scanner.
- Preserved original PDF layout lab, standalone tools, and existing local runtime/data files.
- Added academic bridge, student account lifecycle/recovery, workspace previews, and sync progress/planning improvements.
- Kept release metadata at v2026.024; v2026.025 Question Bank changes remain excluded.
- Updated student-account regression checks to match required-login behavior.

# OMR revision history

| Version | Feature updates |
|---|---|
| **2026.020** | Analytics 2.0 student learning report (exactly two A4 pages) and administrative diagnostic report (up to eight pages) from published results. Shared accuracy, coverage, marks gap, and topic categories. Peer counts and confidential notes stay off the student PDF. See the [complete v2026.020 release notes](docs/Release-2026.020.md). |
| **2026.019** | Scorecard PDF file name uses roll number and student name; selected print sections export even when collapsed; High-Skip vs High-Wrong common/skip-only/wrong-only lists with peer counts; Bulk Export print view keeps its payload across a new tab. See the [complete v2026.019 release notes](docs/Release-2026.019.md). |
| **2026.018** | Results RWL and gradient accuracy charts in one row; scorecard Print/PDF section choices and bulk export; NEET/JEE subject order; learning insights (strengths, skip vs wrong, difficulty bands, carryover); multi-concept under More; exam-card tagging with red Incomplete; tagging stays open after publish. See the [complete v2026.018 release notes](docs/Release-2026.018.md). |
| **2026.017** | Live/Test online tagging subdomain in Settings → Sync. Class Results and student scorecards show subject accuracy bars plus ranked Left/Wrong chapter–topic lists with short labels and subject filters. Exam cards and the Question tagging table show teacher progress. See the [complete v2026.017 release notes](docs/Release-2026.017.md). |
| **2026.016** | Settings → Sync lets admins publish Exams, Syllabus, and Teachers independently. GVOMR pulls teacher tags every two minutes, fills unmapped questions, and queues conflicts and missing syllabus entries for review. Class and section selectors are sorted and retain saved choices. See the [complete v2026.016 release notes](docs/Release-2026.016.md). |
| **2026.015** | Cumulative changes since v2026.011: version notes in the update popup and Settings → Update History; inline syllabus Class, Unit and Branch editing; upload and evaluation progress; IIT-JEE ADV scoring; student reports and old exam marks; teacher profiles and exam allotments; Hostinger tagging; Linux deployment preparation and a Windows LAN startup fix. See the [complete v2026.015 release notes](docs/Release-2026.015.md). |
| **2026.014** | Development milestone for student reports and previous-test imports; included in v2026.015. |
| **2026.013** | Development milestone for IIT-JEE ADV marking; included in v2026.015. |
| **2026.012** | Development milestone for upload and evaluation progress; included in v2026.015. |
| **2026.011** | Added **Edit Test ID** for new and draft exams. Added **Edit** on the Subjects page to change names and codes without breaking existing exam or syllabus links. Redesigned the RWL Excel rank-list summary with padded counts, bold wrong counts and marks, and a separate print-ready **Result sheet**. Invalid responses receive the wrong-answer penalty and count under **W** in compact rank lists; detailed reports still list them separately. |
| **2026.010** | Added **Student scorecard** links to the Excel rank-list summary for published results. The web rank list now explains when scorecards are unavailable. Includes the 2026.009 changes. |
| **2026.009** | Added multi-class checkboxes to exam assignments and templates. Added a **Rank list summary** tab to RWL Excel exports, with one combined R/W/L column per subject. Intermediate local build. |
| **2026.008** | Put **Subject, Chapter, Topic, and Subtopic** dropdowns side by side next to each question number in the exam tagging screen. |
| **2026.007** | Included direct multi-page feeder scanning with optional black-and-white compression. Added subject-scoped teacher logins, question tagging, and admin approval for suggested syllabus entries. |
| **2026.006** | Full offline Windows installer with an **Enable LAN hosting** option for the main PC. Included the LAN address display and GitHub certificate fix. |
| **2026.005** | Fixed GitHub update checks on affected Windows PCs by using Windows’ native certificate validation. |
| **2026.004** | Showed the main PC’s IP address and port under **Other PCs**. Added the batch workflow for publishing Windows updates. |
| **2026.003** | Made LAN startup use `OMR Port.txt`. Shipped updater support for sequential version numbers while preserving existing data and activation settings. |
| **2026.002** | Switched to the `YYYY.NNN` version format and verified LAN startup using the configured port. Local build. |
| **2026.001** | Proposed starting number; no separate build found. |

## Earlier date-based builds

- **2026.12.12.1–.2** — Added automatic LAN startup from the Windows launcher, then made it read `OMR Port.txt`. Superseded by 2026.002.
- **2026.12.11.3** — Added multi-page Windows feeder scanning, optional black-and-white compression, and multi-page PDF uploads.
- **2026.12.11.2** — Refreshed the Windows launcher, showed the version beside **Designed by SID**, and let users choose Software, Database Schema, or Layout Templates updates independently.
- **2026.12.11.1** — Improved OMR Studio with adjustable frame spacing, print-ready PDFs, and numeric answer options.
- **2026.12.10.3** — Windows installer with a MAC identification fix and a step-by-step installation progress display.

The [Windows update channel](https://github.com/pSeUdO90/omr-software-releases/releases) lists published Windows packages. This revision history also includes local and intermediate builds.
