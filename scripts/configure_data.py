"""Configure an existing copied data folder; only file locations may change."""
import argparse,json,sqlite3,sys
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PATH_COLUMNS={'app_settings':['logo_path','processed_images_dir'],'omr_layouts':['sample_path'],
              'exams':['sample_path'],'exam_sheets':['stored_path','overlay_path']}

def rebase(database:Path,old_root:str,new_root:Path):
    old=old_root.replace('\\','/').rstrip('/');new=str(new_root)
    db=sqlite3.connect(database);updates=[]
    try:
        with db:
            for table,columns in PATH_COLUMNS.items():
                for col in columns:
                    for rowid,value in db.execute(f'SELECT rowid,"{col}" FROM "{table}"').fetchall():
                        normalized=(value or '').replace('\\','/')
                        if normalized.casefold()==old.casefold() or normalized.casefold().startswith(old.casefold()+'/'):
                            suffix=normalized[len(old):].lstrip('/')
                            changed=str(new_root.joinpath(*suffix.split('/'))) if suffix else new
                            db.execute(f'UPDATE "{table}" SET "{col}"=? WHERE rowid=?',(changed,rowid));updates.append([table,rowid,col])
            assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    finally:db.close()
    return updates

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--data-root');parser.add_argument('--new',action='store_true')
    parser.add_argument('--program-root',type=Path,default=ROOT);args=parser.parse_args()
    entered=args.data_root or input('Data folder path (database and uploads): ').strip().strip('"')
    if not entered:raise SystemExit('Enter a data-folder path.')
    root=Path(entered).expanduser().resolve();database=root/'database/omr.db';marker=root/'data-location.json'
    if root==args.program_root.resolve() or root.is_relative_to(args.program_root.resolve()):raise SystemExit('Choose a data folder outside the program folder.')
    if not database.exists():
        if not args.new:raise SystemExit('No database found. Copy your data folder here first, or use --new for a separate empty installation.')
        database.parent.mkdir(parents=True,exist_ok=True);sqlite3.connect(database).close()
    if marker.exists():
        old=json.loads(marker.read_text(encoding='utf-8'))['data_root']
        if Path(old)!=root:
            backups=root/'backups';backups.mkdir(exist_ok=True)
            with sqlite3.connect(database) as src,sqlite3.connect(backups/('before-path-change-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db')) as dst:src.backup(dst)
            print('Updated',len(rebase(database,old,root)),'file references. Accounts and results are unchanged.')
    for folder in ['uploads','processed','backups']:(root/folder).mkdir(exist_ok=True)
    marker.write_text(json.dumps({'data_root':str(root)},indent=2),encoding='utf-8')
    (args.program_root/'OMR Data Path.txt').write_text(str(root)+'\n',encoding='utf-8')
    print('Saved OMR Data Path.txt. Start OMR.cmd will read it on every start.')


def relocate_on_start(root:Path):
    marker=root/'data-location.json'
    if not marker.exists():return
    old=json.loads(marker.read_text(encoding='utf-8'))['data_root']
    if Path(old)==root:return
    database=root/'database/omr.db';backup=root/'backups';backup.mkdir(exist_ok=True)
    with sqlite3.connect(database) as src,sqlite3.connect(backup/('before-path-change-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db')) as dst:src.backup(dst)
    print('Reconnected',len(rebase(database,old,root)),'file paths to the configured data folder.')
    marker.write_text(json.dumps({'data_root':str(root)},indent=2),encoding='utf-8')
if __name__=='__main__':main()
