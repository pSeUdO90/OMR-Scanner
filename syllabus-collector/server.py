"""Share the syllabus form on a local network and collect responses in SQLite."""

import argparse
from contextlib import closing
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "responses.sqlite3"
HEADERS = ("Subject", "Class", "Chapter", "Topic", "Subtopic")
MODE_ATTRIBUTE = 'data-collection-mode="local"'
MAX_BODY = 512 * 1024


def load_page():
    local_page = (ROOT / "index.html").read_text(encoding="utf-8")
    _, catalog_script = local_page.split('<script type="application/json" id="catalog">', 1)
    catalog = json.loads(catalog_script.split("</script>", 1)[0])
    return catalog, local_page.replace(MODE_ATTRIBUTE, 'data-collection-mode="shared"', 1).encode("utf-8")


def clean(value, label, limit):
    if not isinstance(value, str) or re.search(r"[\x00\ud800-\udfff]", value):
        raise ValueError(f"{label} must be text.")
    value = " ".join(value.split())
    if not value or len(value) > limit:
        raise ValueError(f"{label} must be 1 to {limit} characters.")
    return value


def submission_rows(data, catalog):
    if not isinstance(data, dict):
        raise ValueError("Send a syllabus submission.")
    subject, class_name, chapter = data.get("subject"), data.get("className"), data.get("chapter")
    if not isinstance(subject, str) or subject not in catalog:
        raise ValueError("Choose a listed subject.")
    if not isinstance(class_name, str) or class_name not in catalog[subject]:
        raise ValueError("Choose a class listed for the selected subject.")
    if chapter not in catalog[subject][class_name]:
        raise ValueError("Choose a chapter listed for the selected subject and class.")
    topics = data.get("topics")
    if not isinstance(topics, list) or not topics:
        raise ValueError("Add at least one topic.")
    rows = []
    for topic in topics:
        if not isinstance(topic, dict) or not isinstance(topic.get("subtopics"), list):
            raise ValueError("Each topic needs a name and a list of subtopics.")
        name = clean(topic.get("name"), "Topic", 160)
        subtopics = [clean(subtopic, "Subtopic", 160) for subtopic in topic["subtopics"]] or [""]
        rows.extend((subject, class_name, chapter, name, subtopic) for subtopic in subtopics)
    return rows


def create_database(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS responses (
                id INTEGER PRIMARY KEY,
                subject TEXT NOT NULL, class_name TEXT NOT NULL, chapter TEXT NOT NULL,
                topic TEXT NOT NULL, subtopic TEXT NOT NULL, entry_key TEXT NOT NULL UNIQUE
            )
        """)


def save_rows(path, rows):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.executemany("""
            INSERT INTO responses (subject, class_name, chapter, topic, subtopic, entry_key)
            VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(entry_key) DO NOTHING
        """, (
            (*row, json.dumps([unicodedata.normalize("NFKC", value).lower() for value in row]))
            for row in rows
        ))
        return db.total_changes


def spreadsheet_cell(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def export_rows(path, output):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT subject, class_name, chapter, topic, subtopic FROM responses ORDER BY id")
        with output.open("x", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(HEADERS)
            writer.writerows(map(spreadsheet_cell, row) for row in rows)


def make_handler(db_path):
    catalog, page = load_page()

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def send_body(self, status_code, content_type, body):
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status_code, value):
            self.send_body(status_code, "application/json", json.dumps(value).encode("utf-8"))

        def do_GET(self):
            if urlsplit(self.path).path in ("/", "/index.html"):
                self.send_body(200, "text/html; charset=utf-8", page)
            else:
                self.send_error(404)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/submissions":
                self.send_error(404)
                return
            if self.headers.get_content_type() != "application/json":
                self.send_json(415, {"error": "Send the form as JSON."})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = 0
            if not 0 < size <= MAX_BODY:
                self.send_json(413, {"error": "The submission is empty or too large. Save a smaller batch."})
                return
            try:
                data = json.loads(self.rfile.read(size).decode("utf-8"))
            except (UnicodeError, ValueError, RecursionError, TimeoutError):
                self.send_json(400, {"error": "Could not read the submission."})
                return
            try:
                rows = submission_rows(data, catalog)
                saved = save_rows(db_path, rows)
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            except sqlite3.Error as error:
                self.log_error("Save failed: %s", error)
                self.send_json(503, {"error": "The shared collection is temporarily unavailable."})
                return
            self.send_json(200, {"saved": saved})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the shared form")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--db", type=Path, default=DEFAULT_DB)
    export = commands.add_parser("export", help="Export collected responses to a new CSV file")
    export.add_argument("output", type=Path)
    export.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    try:
        if args.command == "export":
            export_rows(args.db, args.output)
            print(f"Exported responses to {args.output.resolve()}")
            return
        create_database(args.db)
        with ThreadingHTTPServer((args.host, args.port), make_handler(args.db)) as server:
            host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
            print(f"Syllabus Collector: http://{host}:{server.server_port}/", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
