# Syllabus Collector

The form starts with the Subject, Class, and Chapter choices from `syllabus-library.xlsx`. Select a subject and Class 11 or Class 12 to see the chapters for that combination. Use **Add topic**, then **Add subtopic** under each topic, and finish with **Save entries**. A topic can also be saved without subtopics.

Mathematics covers all 14 units of the [NTA JEE Main 2027 Paper 1 syllabus](https://jeemain.nta.nic.in/document/syllabus-2027/). NTA does not mark units by class. The form groups them into 15 Class 11 and 12 Class 12 chapter choices using the [CBSE 2026–27 Mathematics curriculum](https://cbseacademic.nic.in/web_material/CurriculumMain27/SecPart2/Maths_SecP2_2026-27.pdf) as a guide. Shared units such as functions, probability, and 3D geometry are split by class. Linear Programming and Mathematical Reasoning are not in the NTA Mathematics syllabus for this edition.

## Send the form as a file

Open or share `index.html`. It works offline and needs no installation. Responses stay in each contributor’s browser; ask them to use **Download CSV** and return the file. The same HTML can also be hosted as a static page, with the same download workflow.

## Share one link and collect responses together

From the repository folder, start the form with Python 3:

```powershell
python .\syllabus-collector\server.py serve --host 0.0.0.0
```

Open `http://localhost:8765/` to preview. For contributors on the same local network, share `http://YOUR-PC-IP:8765/`, using your PC’s LAN IPv4 address (`ipconfig` on Windows). Keep the server running while people submit. Anyone who can reach the link can submit. Use this server on a trusted local network; it is not a public Internet deployment.

Responses are saved in `syllabus-collector/responses.sqlite3` and retained across restarts. To download everyone’s responses, run this from another terminal on the host:

```powershell
python .\syllabus-collector\server.py export .\syllabus-responses.csv
```

The CSV opens in Excel and uses the original column order: **Subject, Class, Chapter, Topic, Subtopic**. Each subtopic gets one row, and topics without subtopics get one row with the Subtopic cell blank. An export only includes collected rows; it does not overwrite the source workbook. Export to a new filename each time.

## Publish online with Google Sheets

The public web app writes to the [Responses tab](https://docs.google.com/spreadsheets/d/1fcy27oyotB7nB5LLStAUxW_FoDjM2cOaqsw7e0_kPlM/edit#gid=1388597633) without modifying the syllabus tab. The two existing local rows have already been copied there.

1. Sign in with a Google account that can edit the destination spreadsheet and [create a standalone Apps Script project](https://script.google.com/create).
2. Replace the project's `Code.gs` with the contents of [Code.gs](Code.gs). Add an HTML file named `Index`, then replace its contents with [index.html](index.html).
3. Choose **Deploy → New deployment → Web app**. Set **Execute as** to **Me** and **Who has access** to **Anyone** if contributors should not have to sign in. Authorize Google Sheets access and deploy.
4. Share the deployment URL ending in `/exec`, not the spreadsheet link or `/dev` preview. Open the `/exec` link in a private window to verify access. The PC and the local server do not need to be running for this version.

To update the existing public link with new chapter choices, replace the contents of `Index.html` in the same Apps Script project with the current [index.html](index.html). Then use **Deploy → Manage deployments → Edit → New version → Deploy**. This keeps the existing `/exec` URL. Updating the spreadsheet alone does not change the form's dropdowns.

The spreadsheet currently allows link visitors to edit it directly. If only organizers should see or change responses, restrict spreadsheet sharing separately and give contributors only the web app link. The deployment can still write as the signed-in owner.
