"""Read OMR Data Path.txt on every start; do not put user data beside code."""
import argparse,os,subprocess,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');parser.add_argument('--lan',action='store_true')
parser.add_argument('--port',type=int,default=int((ROOT/'OMR Port.txt').read_text().strip()) if (ROOT/'OMR Port.txt').exists() else 5175)
args=parser.parse_args()
sys.path.insert(0,str(ROOT/'backend'))
from app.storage_location import data_root
root=data_root()
from app.machine_license import require_licensed_machine
require_licensed_machine(force=True)
if not (root/'database/omr.db').exists():
    raise SystemExit('Database not found at '+str(root/'database/omr.db')+'. Check OMR Data Path.txt or run Setup OMR.cmd. No empty replacement database was created.')
env=os.environ.copy();env.pop('OMR_DATA_DIR',None);env.pop('OMR_UPLOAD_DIR',None)
env.update(OMR_STORAGE_ROOT=str(root),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
if args.check:
    import uvicorn,fastapi,cv2,pypdfium2
    print('OMR runtime ready. Data folder: '+str(root));sys.exit()
from configure_data import relocate_on_start
relocate_on_start(root)
print('Data folder: '+str(root));print(f'Open http://127.0.0.1:{args.port}/ . Keep this window open.')
raise SystemExit(subprocess.call([sys.executable,'-m','uvicorn','app.main:app','--app-dir',str(ROOT/'backend'),
    '--host','0.0.0.0' if args.lan else '127.0.0.1','--port',str(args.port),'--no-access-log'],cwd=ROOT,env=env))
