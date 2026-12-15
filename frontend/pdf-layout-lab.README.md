# PDF layout importer

The compiled editor in `public/layout-lab` is served inside the existing OMR app.
No new Python dependencies, cloud API, or database migration is required.

Use **OMR layouts → Import layout from PDF**. Save directly to OMR, select the
layout when creating an exam, and print/evaluate through the normal workflow.
The native layout preserves oval dimensions, individual bubble positions, section
gaps, and the printed digit order. Layouts used by an exam can only be saved as copies.

Editable source is in `pdf-layout-lab`. To rebuild it with Node 24 LTS:

```powershell
npm --prefix pdf-layout-lab ci
npm run build:pdf-importer
npm run build
```

The importer is a self-contained React/TypeScript browser application. PDF.js,
fonts and other support assets are bundled locally. Detection runs in a worker;
the authenticated parent page handles server saves. The PDF stays in the browser;
the editable project, including its reference image, is saved to the OMR server.

Standalone hosting: upload the contents of the importer's built `dist` folder to
an HTTPS static website. The standalone editor supports project JSON, vector PDF,
SVG and exact-coordinate mapping exports. The legacy Studio JSON export reflows
into the older Studio grid and must be reviewed and printed as a new sheet.

Detection works best with clear, blank digital PDFs. Scans can provide bubble
geometry but do not have OCR text recognition. Logos, arbitrary artwork and exact
original typefaces are not reconstructed. Review labels and fields, add four
corner alignment markers if missing, and test a print at 100% scale before use.
