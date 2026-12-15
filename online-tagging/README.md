# Hostinger-only online question tagging

Live site: https://omr.jeeneetprep.in
Local OMR: http://127.0.0.1:5180
GVOMR v2026.016 adds automatic online tag pulls.

No Google services, Apps Script, Google Sheets, VPS, Node or Python server is required on the hosting account. PHP 8.2 or later stores catalog and tags in private files outside public_html, with exclusive write locks, atomic commits and a previous-state recovery copy.

Hosting layout (the domain root shown in File Manager):
- public_html/: index.html, styles.css, app.js, logic.js, api.php, publish.php, storage.php, .htaccess
- omr-private/config.php: private publishing secret and teacher password hashes
- omr-private/storage/: generated catalog/tag storage and previous-state snapshot
- omr-private/rate-limits/: login throttling records

Upload the separate private config.php to omr-private, never to public_html. The configuration prepared for this account has Sujit Maharana's Physics-only login using the same supplied password. The password is stored as a hash; the local OMR password was not changed.

Use **Settings → Sync** in GVOMR to publish Exams, Syllabus, or Teachers. With the matching Hostinger files deployed, GVOMR pulls saved tags every two minutes while its server is running. It fills unmapped questions and queues conflicts and suggested syllabus entries for admin review. See [the deployment and workflow guide](../docs/Online-Tagging.md) for the upload file list, connection settings, and review instructions.

Keep off-site backups of the complete omr-private folder. Replacing public website files for updates must preserve omr-private. The generated state.previous.json is a recovery copy, not a substitute for backups.

Verification: the isolated PHP integration covers signed publication and the round trip from online teacher submissions to local mappings and review.
