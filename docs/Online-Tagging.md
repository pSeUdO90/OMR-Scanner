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

In local **Settings → Sync**, open **Connection settings** and enter `https://omr.jeeneetprep.in/publish.php` and the matching private publishing secret. Choose **Exams**, **Syllabus**, **Teachers**, or any combination, then click **Sync selected**. Exams includes teacher allotments; Teachers includes online teacher credentials and subject permissions. Unselected categories and existing tags stay unchanged. Sync Exams and Syllabus together if an exam refers to a syllabus not yet online, or if retiring a syllabus still used by online exams.

Deploy the matching public files `publish.php`, `storage.php`, `api.php`, `app.js`, and `index.html` from `online-tagging/public/` to the site's `public_html`. Do not replace `omr-private` or its saved records. Student data, marks, scans, answer keys and non-teacher accounts are never included. After resetting a teacher's password, sync Teachers again.

With the connection configured, the GVOMR server checks Hostinger for teacher tags every **2 minutes**, even if no browser is open. Run it on the main computer that holds the shared database. If another installation has the connection configured but uses a separate database, turn off automatic pulls there in **Settings → Sync → Connection settings**. You can also use **Pull online tags now** and see the last successful check on that page.

GVOMR imports valid tags only into unmapped questions. Existing local mappings, notes, difficulty and skill are preserved; later changes to an imported question are not applied automatically. In **Exam → Syllabus mapping → Online tag review**, compare conflicting selections and choose whether to use the online tags or keep the local ones. For a missing syllabus entry submitted via **More → Suggest a missing chapter, topic or subtopic**, add it in the Syllabus library if approved, map the question, then close the review. No suggestion creates a syllabus entry by itself. Retried pulls don't duplicate mappings or reopen unchanged reviews. Internet outages don't affect saved online submissions; later checks retry the pull.

## Test website

The same website files run at [omrtest.jeeneetprep.in](https://omrtest.jeeneetprep.in) in a separate Hostinger website. Its `omr-private` directory, publishing secret, teacher logins, and tag records are independent of the live website. Do not copy the live `omr-private` directory to the test site.

In **Settings → Sync → Online tagging subdomain**, choose **Live** or **Test**. The choice is kept in the current browser session. **Sync selected** and **Open form** use the chosen site. Test mode starts with no categories selected, so you explicitly choose what to send. **Preview test tags** reads test submissions without importing them into the working database. Selecting Test does not pause or redirect the Live automatic pull. Each website uses its own secret in **Connection settings**.

Keep off-site backups of the complete omr-private folder. Replacing public website files for updates must preserve omr-private. The generated state.previous.json is a recovery copy, not a substitute for backups.

Verification: the isolated PHP integration covers selective publication and the round trip from a teacher's online submission to local mapping and admin review, without touching live data.
