"""Consistent backup: stop the app before copying its media and database."""
import argparse,sqlite3,shutil
from pathlib import Path
parser=argparse.ArgumentParser();parser.add_argument('source',type=Path);parser.add_argument('destination',type=Path);args=parser.parse_args()
source=args.source.resolve();destination=args.destination.resolve()
if destination.exists() or destination.is_relative_to(source):raise SystemExit('Use a new backup folder outside the data folder.')
if not (source/'database/omr.db').is_file():raise SystemExit('Database not found.')
shutil.copytree(source,destination,ignore=shutil.ignore_patterns('omr.db','omr.db-wal','omr.db-shm','backups','.academic-server.lock'))
with sqlite3.connect((source/'database/omr.db').as_uri()+'?mode=ro',uri=True) as original,sqlite3.connect(destination/'database/omr.db') as target:
    original.backup(target)
    if target.execute('pragma integrity_check').fetchone()[0]!='ok':raise SystemExit('Backup failed integrity check.')
print('Backup completed:',destination)
