# Hostinger-only online question tagging

Live site: https://omr.jeeneetprep.in
Local OMR: http://127.0.0.1:5180
Version remains 2026.015.

No Google services, Apps Script, Google Sheets, VPS, Node or Python server is required on the hosting account. PHP 8.2 or later stores catalog and tags in private files outside public_html, with exclusive write locks, atomic commits and a previous-state recovery copy.

Hosting layout (the domain root shown in File Manager):
- public_html/: index.html, styles.css, app.js, logic.js, api.php, publish.php, storage.php, .htaccess
- omr-private/config.php: private publishing secret and teacher password hashes
- omr-private/storage/: generated catalog/tag storage and previous-state snapshot
- omr-private/rate-limits/: login throttling records

Upload the separate private config.php to omr-private, never to public_html. The configuration prepared for this account has Sujit Maharana's Physics-only login using the same supplied password. The password is stored as a hash; the local OMR password was not changed.

Local Settings > Online tagging has https://omr.jeeneetprep.in/publish.php and the matching private publishing secret. After uploading private configuration, click Push online tagging data. Repeat the push after changing exams or syllabuses. Publishing replaces catalog metadata but preserves saved tagging records. Student data, marks, scans, answer keys and local accounts are excluded from the catalog.

The website has separate credentials with the same chosen password, not a live connection to local login. Later local password resets do not automatically update the website account. No collected tags are automatically imported into local exam mappings yet.

Keep off-site backups of the complete omr-private folder. Replacing public website files for updates must preserve omr-private. The generated state.previous.json is a recovery copy, not a substitute for backups.

Verification: isolated PHP end-to-end test covers signed publication, invalid signatures, login/logout, Origin and CSRF checks, subject restrictions, save/load, duplicate receipts, stale revisions and repush preservation. Five local backend tests and frontend typecheck/build passed.
