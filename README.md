# OMR Reader

Web app for Gyana Vikash–style OMR evaluation: student roll import, subject mapping, layout selection, exam setup, scan upload, bubble scoring, and Right / Wrong / Left (RWL) results.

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

## Workflow

1. **Students** — add rows or upload an XLSX (`Roll No`, `Student Name`, `Gender`, `Class`, `Section`, `Session`).
2. **Subjects** — maintain Physics / Chemistry / Biology (or your own).
3. **Layouts** — pick Gyana Vikash 180 (PCB), Standard 100, or JEE Main 90.
4. **Exams** — name, date, type, duration, marking scheme (`+4/-1/0` by default), layout, and start–end question map per subject.
5. **Answer key** — paste an `ABCD...` string.
6. **Upload** scanned sheets, capture a stack with **Scan from Feeder**, or generate a sample filled sheet.
7. **Evaluate** — timing-mark alignment, roll read, bubble fill, match to the student list.
8. **Publish** RWL analysis by subject and overall.

### Scan directly from Windows

Open OMR on the Windows computer connected to the scanner and go to **Evaluation → Scan from Feeder**. Select a scanner, load the answer sheets in its automatic document feeder (ADF), and choose **Scan Full Stack**. OMR requests single-sided 300 dpi scans from the feeder until it is empty, and adds each page as a separate sheet in the selected exam. The scanner must expose its feeder through the installed Windows scan driver (WIA), including on multifunction printers. There is no flatbed fallback.

Grayscale PNG storage is the default to preserve faint marks. **Black & white (smaller files)** stores one-bit PNGs; check a sample for faint marks before using this mode for grading. If the driver reports a failed scan (such as a paper jam), no sheets from that job are added. Reload the full stack before retrying. For devices without a WIA feeder or browsers connected to remotely hosted OMR, scan to a multi-page PDF with the device's software and use **Upload Sheets**.

## Tests

```bash
cd backend && ../.venv/bin/pytest -q
```
