# OMR Software v2026.019

## Scorecard Print / PDF

- **Save as PDF** suggests the file name `<roll_no> <Student Full name>` (also shown in the print picker).
- Sections you tick for Print / PDF are **included even when those panels are collapsed** on screen.
- Subject filters are cleared for the export so the full selected content is printed.

## High-Skip vs High-Wrong

- Learning Insights splits topics into **common** (skip and wrong), **skip only**, and **wrong only**.
- Each topic shows the student’s flagged questions and a **peer** summary (other evaluated students’ right / wrong / left on those questions).

## Bulk Export

- Opening the bulk print view from Results stores the selection in **localStorage** and puts sheet IDs (and section flags) in the URL.
- The new tab can reload the scorecards even if session storage was empty (`noopener`), so “No bulk export payload” should no longer appear after a normal Open Print View.

## Upgrade

Install the Software update on the main GVOMR computer; browsers using it over LAN do not need a separate installation. Existing database and scans are kept.
