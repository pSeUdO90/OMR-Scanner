"""Export stopped Windows data to a NEW folder; never edit the source database."""
import argparse,json,shutil,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from configure_data import PATH_COLUMNS

def export_data(source,destination):
    source=source.resolve();destination=destination.resolve()
    if destination.exists() or destination.is_relative_to(source):raise ValueError('Choose a new destination outside the source folder')
    database=source/'database/omr.db'
    if not database.is_file():raise ValueError('Source database does not exist')
    if any(p.is_symlink() for p in source.rglob('*')):raise ValueError('Resolve linked files before exporting')
    shutil.copytree(source,destination,ignore=shutil.ignore_patterns('omr.db','omr.db-wal','omr.db-shm','backups'))
    with sqlite3.connect(database.as_uri()+'?mode=ro',uri=True) as original,sqlite3.connect(destination/'database/omr.db') as target:original.backup(target)
    with sqlite3.connect(destination/'database/omr.db') as db:
        for table,columns in PATH_COLUMNS.items():
            if not db.execute("select 1 from sqlite_master where type='table' and name=?",(table,)).fetchone():continue
            for column in columns:
                for rowid,value in db.execute(f'SELECT rowid,"{column}" FROM "{table}"').fetchall():
                    if not value:continue
                    old=Path(value)
                    if old.is_symlink() or (old.is_dir() and any(p.is_symlink() for p in old.rglob('*'))):raise ValueError('Resolve linked data assets before exporting')
                    if not old.exists():raise ValueError(f'Missing {table}.{column}: {old}. Source was not modified.')
                    if old.is_relative_to(source):new=destination/old.relative_to(source)
                    else:
                        new=destination/'imported_files'/table/str(rowid)/column/old.name
                        new.parent.mkdir(parents=True,exist_ok=True)
                        if old.is_dir():shutil.copytree(old,new)
                        else:shutil.copy2(old,new)
                    db.execute(f'UPDATE "{table}" SET "{column}"=? WHERE rowid=?',(str(new),rowid))
        if db.execute("select 1 from sqlite_master where name='user_sessions'").fetchone():db.execute('delete from user_sessions')
        if db.execute('pragma integrity_check').fetchone()[0]!='ok':raise ValueError('Export integrity check failed')
    (destination/'data-location.json').write_text(json.dumps({'data_root':str(destination)}),encoding='utf-8')
    (destination/'EXPORT-COMPLETE.txt').write_text('Complete export. Copy the CONTENTS of this folder to hosting/data. Sign in again on the hosted app.',encoding='utf-8')
    return destination

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True);parser.add_argument('--destination',type=Path,required=True);parser.add_argument('--offline-confirmed',action='store_true');args=parser.parse_args()
    if not args.offline_confirmed:raise SystemExit('Stop OMR first, then add --offline-confirmed. Source data is never modified.')
    print(export_data(args.source,args.destination))
