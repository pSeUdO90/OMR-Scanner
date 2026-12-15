// Standalone Google Apps Script project for the public form.
const SPREADSHEET_ID = '1fcy27oyotB7nB5LLStAUxW_FoDjM2cOaqsw7e0_kPlM';
const RESPONSES_TAB = 'Responses';
const HEADERS = ['Subject', 'Class', 'Chapter', 'Topic', 'Sub-Topic'];
const MAX_ROWS_PER_SUBMISSION = 500;

function doGet() {
  const index = readIndex_().replace(
    'data-collection-mode="local"',
    'data-collection-mode="sheets"'
  );
  return HtmlService.createHtmlOutput(index)
    .setTitle('Syllabus Collector')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function readIndex_() {
  return HtmlService.createHtmlOutputFromFile('Index').getContent();
}

function readCatalog_() {
  const match = /<script type="application\/json" id="catalog">([\s\S]*?)<\/script>/.exec(readIndex_());
  if (!match) throw new Error('Missing syllabus catalog in Index.html.');
  return JSON.parse(match[1]);
}

function cleanName_(value, label) {
  const clean = typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '';
  if (!clean || clean.length > 160 || clean.includes('\u0000')) {
    throw new Error(`${label} must be 1 to 160 characters.`);
  }
  return clean;
}

function submissionRows_(data, catalog) {
  const {subject, className, chapter, topics} = data || {};
  const owns = (object, key) => typeof key === 'string' && Object.prototype.hasOwnProperty.call(object, key);
  if (!owns(catalog, subject) || !owns(catalog[subject], className) ||
      typeof chapter !== 'string' || !catalog[subject][className].includes(chapter)) {
    throw new Error('Choose a chapter listed for the selected subject and class.');
  }
  if (!Array.isArray(topics) || !topics.length) throw new Error('Add at least one topic.');
  const rows = [];
  for (const topic of topics) {
    if (!topic || !Array.isArray(topic.subtopics)) throw new Error('Add a valid topic.');
    const name = cleanName_(topic.name, 'Topic');
    if (rows.length + (topic.subtopics.length || 1) > MAX_ROWS_PER_SUBMISSION) {
      throw new Error(`Save at most ${MAX_ROWS_PER_SUBMISSION} rows at a time.`);
    }
    if (!topic.subtopics.length) rows.push([subject, className, chapter, name, '']);
    else for (const subtopic of topic.subtopics) {
      rows.push([subject, className, chapter, name, cleanName_(subtopic, 'Subtopic')]);
    }
  }
  return rows;
}

function rowKey_(row) {
  return JSON.stringify(row.map(value => String(value).trim().replace(/\s+/g, ' ').normalize('NFKC').toLowerCase()));
}

function spreadsheetText_(value) {
  // Sheets interprets leading "=" as a formula; an apostrophe marks literal text.
  return /^[=+\-@']/.test(value) ? "'" + value : value;
}

function appendResponses_(rows) {
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const sheet = SpreadsheetApp.openById(SPREADSHEET_ID).getSheetByName(RESPONSES_TAB);
    if (!sheet) throw new Error('Missing Responses tab.');
    const lastRow = sheet.getLastRow();
    const existing = lastRow ? sheet.getRange(1, 1, lastRow, HEADERS.length).getValues() : [];
    if (lastRow && !HEADERS.every((label, index) => existing[0][index] === label)) {
      throw new Error('Unexpected Responses headers.');
    }
    const seen = new Set(existing.slice(1).map(rowKey_));
    const fresh = rows.filter(row => {
      const key = rowKey_(row);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    if (!fresh.length) return 0;
    const values = fresh.map(row => row.map(spreadsheetText_));
    if (!lastRow) values.unshift(HEADERS);
    const remaining = lastRow + values.length - sheet.getMaxRows();
    if (remaining > 0) sheet.insertRowsAfter(sheet.getMaxRows(), remaining);
    sheet.getRange(lastRow + 1, 1, values.length, HEADERS.length).setNumberFormat('@').setValues(values);
    SpreadsheetApp.flush();
    return fresh.length;
  } finally {
    lock.releaseLock();
  }
}

function saveSubmission(data) {
  let catalog;
  try {
    catalog = readCatalog_();
  } catch (error) {
    console.error(error);
    return {error: 'The form catalog is unavailable.'};
  }
  let rows;
  try {
    rows = submissionRows_(data, catalog);
  } catch (error) {
    return {error: error.message};
  }
  try {
    return {saved: appendResponses_(rows)};
  } catch (error) {
    console.error(error);
    return {error: 'Could not save to Google Sheets.'};
  }
}
