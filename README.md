# OMR Reader

Web app for Gyana Vikash–style OMR evaluation: student roll import, subject mapping, layout selection, exam setup, scan upload, bubble scoring, and Right / Wrong / Left (RWL) results.

Current consolidated baseline: **v2026.024**, including Academic Suite improvements. Next planned release: **v26**. See [workspace notes](WORKSPACE.md), [v2026.024 release notes](docs/Release-2026.024.md), and the [v26 draft](docs/Release-v26-Draft.md).

## Run locally

```bash
./scripts/cloud-agent-install.sh
cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend && npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to port 8000.

### Windows (PowerShell)

Use Python 3.12 for the pinned dependencies. From the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend install
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

In another terminal, run `npm.cmd --prefix frontend run dev`.

### Use one Windows PC as the LAN host

On the main PC only, put **Start OMR LAN.bat** beside `OMR.exe` (or `Start OMR.cmd`). With the LAN-aware launcher, start OMR normally: the launcher starts the batch automatically and stops it when OMR closes. Both startup methods use the port in `OMR Port.txt`, or `5175` if the file is absent. On older installations, run the batch directly and leave its window open, or install the matching `scripts/desktop_launcher.py` to enable automatic startup. Close any running OMR before switching modes. Remove the batch from the program folder and restart to return to localhost-only mode.

Connect the other computers to the same trusted private network and open the URL shown under **Other PCs** in the main PC's launcher. If more than one address is shown, use the one on the network those PCs share. All users work with the main PC's configured data folder; the other two computers do not run the batch. If Windows Firewall blocks access, run this once in Administrator PowerShell from the host's OMR program folder:

```powershell
$port = if (Test-Path -LiteralPath 'OMR Port.txt') { [int](Get-Content -LiteralPath 'OMR Port.txt' -Raw) } else { 5175 }
New-NetFirewallRule -DisplayName "OMR LAN $port" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Profile Private -RemoteAddress LocalSubnet
```

## Workflow

1. **Students** — add rows or upload an XLSX (`Roll No`, `Student Name`, `Gender`, `Class`, `Section`, `Session`).
2. **Subjects** — add your subjects or choose **Edit** to change a name or code. Existing exam and syllabus links are kept.
3. **Layouts** — create or import and save an OMR layout; keep bubbles clear of timing tracks and corner markers.
4. **Exams** — name, date, type, duration, [syllabus](docs/Exam-Syllabus.md), marking scheme (`+4/-1/0` by default), layout, and start–end question map per subject. In **Assignment**, check **Edit Test ID** to set a custom numeric ID for a new or draft exam.
5. **Answer key** — choose answers using the layout's options, or import a string such as `ABCD` or `1234`, or a `question,answer` CSV.
6. **Upload** scanned sheets, capture a stack with **Scan from Feeder**, or generate a sample filled sheet.
7. **Evaluate** — timing-mark alignment, roll read, bubble fill, match to the student list.
8. **Publish** RWL analysis by subject and overall.

### Teacher question tagging

1. As an admin, open **Settings → Users**, choose **Teacher — question tagging**,
   and assign the teacher's subject. Edit the account there if the subject changes.
2. The teacher signs in and opens **Question Bank**. Only questions in the assigned
   subject appear. Choose **Tag question**, then pick the chapter, topic, and
   subtopic as available. This changes the tag, not the question or its answers.
3. If an entry is missing, choose **Suggest missing concept** and submit it for
   approval. The existing tag stays in place. The teacher can track the decision
   under **My syllabus requests**.
4. As an admin, open **Question Bank → Review syllabus requests**. **Approve and tag**
   adds the concept and applies it to that question; **Reject** leaves both unchanged.

In **OMR layouts → Open A4 OMR Studio**, choose `ABCD` or `1234` for answer bubbles and set the font, size, and style independently for question numbers and other printed text. Use **Question Block Gap** to space the columns and **Question Number Offset** to move just the numbers. New Date blocks use six digit columns (`DD/MM/YY`); select an older Date block and choose **Use DD/MM/YY** to convert it. Use the preview before printing, especially on layouts with tightly spaced bubbles.

### Scan directly from Windows

Open OMR on the Windows computer connected to the scanner and go to **Evaluation → Scan from Feeder**. Select a scanner, load the answer sheets in its automatic document feeder (ADF), and choose **Scan Full Stack**. OMR requests single-sided 300 dpi scans from the feeder until it is empty, and adds each page as a separate sheet in the selected exam. The scanner must expose its feeder through the installed Windows scan driver (WIA), including on multifunction printers. There is no flatbed fallback.

Grayscale PNG storage is the default to preserve faint marks. **Black & white (smaller files)** stores one-bit PNGs; check a sample for faint marks before using this mode for grading. If the driver reports a failed scan (such as a paper jam), no sheets from that job are added. Reload the full stack before retrying. For devices without a WIA feeder or browsers connected to remotely hosted OMR, scan to a multi-page PDF with the device's software and use **Upload Sheets**.

### Teacher and student workflows

- **Master → Teachers**: add [teacher profiles and logins](docs/Teacher-Profiles.md) and assign teachers to whole classes or individual sections. The exam roster shows the active teachers for its class and sections. Teaching assignments and sign-in permissions are managed separately.
- **Exams → Assignment**: check one or more classes. You can also filter by sections and batch. Leaving all class boxes unchecked means all classes.
- **Exams → Exam roster**: save the expected students from the exam’s selected classes, sections, and batch. Confirm genuine absences and review missing, duplicate, or out-of-roster scans before publishing. Until a roster is saved, existing exams keep their previous publish behavior.
- **Evaluation**: review exceptions against the original scan and detected marks, and retry selected scans.
- **Exams → Question Bank**: maintain reusable multiple-choice questions by syllabus chapter, topic, or subtopic. Keep questions in the bank until you are ready to use them; saving a question does not change any exam or scores.
- **Results**: **Export RWL Excel** opens on **Rank list summary**, with padded `R / W / L` counts, subject marks, and totals. The **Result sheet** tab is formatted for printing, with marks, maximums, and ranks. Compact rank lists include invalid responses in **W**; detailed reports list them separately. After publication, the web rank list and Excel summary both link to printable student scorecards. Excel links open the OMR server used to download the workbook and require sign-in with report access. Staff with permission to publish can also review marking and release history.

For deployments using signed Windows device approval, see the [email approval setup](docs/Device-Approval.md).

### IIT-JEE ADV marking

Choose **Exams → Marking Scheme → IIT-JEE ADV** and an A–D layout. Assign a marking rule to each question range: single-correct, multiple-correct, numerical, or matching-list (one option for the matching combination). The ranges must cover the sheet exactly once. For the official 2026 sequence, load **Paper 1** on a 48-question layout or **Paper 2** on a 54-question layout. Each preset is one 180-mark paper, with three subjects in consecutive question blocks.

- The defaults follow the official [2026 Paper 1](https://jeeadv.ac.in/documents/p1_english.pdf) and [Paper 2](https://jeeadv.ac.in/documents/p2_english.pdf): single-correct **+3/−1**, matching-list **+4/−1**, numerical **+4/0** (use **+2/0** where specified), and blank **0**. Set the multiple-correct penalty to **−2** for papers that use it, such as [2025 Paper 1](https://jeeadv.ac.in/past_qps/2025_1_English.pdf).
- For multiple-correct questions, the exact correct set earns **+4**, a nonempty proper subset earns **+1**, **+2**, or **+3** for the selected correct options, and any wrong option triggers the section penalty. For example, with key `ABD`, `AB` earns **+2** while `AC` gets the penalty.
- Enter or import a key as `question,answer` CSV, using `ABD` for multiple-correct, an exact value or inclusive `min:max` from the official key for numerical answers, and `GG` for grace. During scan review, transcribe numerical responses from the source sheet or explicitly confirm blanks. Letter bubbles do not capture handwritten numbers. Reports show partial credit separately and use the section maximums.

## Evaluation safeguards

- Two marked options are invalid on single-select questions even when one mark is darker. Only multiple-correct sections read multiple options. Invalid responses receive the section's wrong-answer mark.
- Unreadable roll positions display `?`. Automatic assignment requires an exact roll match, including leading zeros; use manual assignment when needed.
- Draft answer keys may be partial. Evaluation and rescoring require an answer or an explicit grace decision for every question. Grace questions count toward the maximum score.
- Malformed keys, invalid options, out-of-range questions, overlapping subject ranges, and invalid marking schemes are rejected.
- Sheets without reliable alignment are marked as errors rather than resized and scored.
- Rankings include only evaluated sheets assigned to a student, with exactly one such sheet per student. Excluded sheets are counted on the results page.
- Publishing requires all sheets to be evaluated, matched, and free of duplicate students. Changes to keys, grace, sheets, or assignments remove the published status so results can be reviewed again.
- Student, subject, layout, exam, evaluation, and report operations check permissions on the server. Shared read endpoints also allow the screens that need those resources; editing and deletion require the corresponding action permission.
- Studio Quality Check detects overlapping blocks and bubbles, contact with timing tracks, corner-marker safety violations, page overflow, invalid geometry, and missing or repeated question numbers. Saving, saving a default, and printing require these failures to be resolved. The server applies the physical checks to Studio saves, updates, imports, blank-sheet exports, and evaluation, including older saved layouts. Older layouts can still be opened in the editor for repair.

## Tests

```bash
cd backend && ../.venv/bin/pytest -q
```

On Windows: `.\.venv\Scripts\python.exe -m pytest -q backend`.
Tests use temporary database and upload storage and do not read or change the normal application database.
For a separate application instance, set `OMR_DATA_DIR` and `OMR_UPLOAD_DIR` before starting the server.

## Frontend checks

From `frontend`, run `npm run typecheck` for strict TypeScript checking and `npm test` for API and layout regression tests. `npm run build` now checks types before creating production assets.
Install dependencies with `npm ci`. Frontend and backend layout tests share `frontend/tests/layout-cases.json` to keep their collision decisions consistent.

## Import an existing OMR PDF

Choose **OMR layouts → Import layout from PDF** to detect and edit measured bubble geometry, then save it directly to the layout library. In the PDF editor, set the answer options and grid typography in the inspector, or select individual text to edit its font and size. Exam-used layouts are saved as copies. Source and rebuilding instructions are in `frontend/pdf-layout-lab.README.md`; setup, Hostinger hosting and review steps are in [the PDF import guide](docs/PDF-Import-Guide.html). Compiled web files are included; no new backend package or database migration is required.

## Student report and historical test marks

Student profiles now include **Report & SWOT** and **Previous tests**. See [Student reports and historical marks](docs/Student-Reports.md) for evidence rules, teacher review, the parent summary and CSV/XLSX import format. Imported marks remain separate from official OMR results and question-level learning evidence.
