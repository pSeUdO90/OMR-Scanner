import hashlib,json,subprocess,sys,time
from pathlib import Path
from types import SimpleNamespace
import httpx,pytest
from fastapi import HTTPException
from PIL import Image,ImageDraw
from app import academic_sync as sync,sync_jobs,sync_progress,bw_omr_images as bw
from test_academic_sync import copies

def test_file_lock_blocks_another_process(tmp_path):
 with sync_jobs.Lease(tmp_path):
  code="from app.sync_jobs import Lease\nfrom fastapi import HTTPException\nimport sys\ntry:\n with Lease(sys.argv[1]):raise RuntimeError('lock unexpectedly acquired')\nexcept HTTPException:print('blocked')\n"
  result=subprocess.run([sys.executable,'-B','-c',code,str(tmp_path)],capture_output=True,text=True,timeout=15,cwd=Path(__file__).resolve().parents[1])
  assert result.returncode==0 and 'blocked' in result.stdout,result.stderr
 with sync_jobs.Lease(tmp_path):pass

def test_expired_session_reauthenticates_once_only():
 seen=[]
 def respond(request):
  seen.append(request.headers.get('authorization'));return httpx.Response(401 if len(seen)==1 else 200,json={'ok':True})
 remote=sync.Remote('old-fixture-session');remote.client.close();remote.client=httpx.Client(transport=httpx.MockTransport(respond));renewed=[];remote.recover=lambda:renewed.append(True) or 'fresh-fixture-session'
 try:assert remote.request('GET','/api/academic-sync/wire/identity')['ok'];assert len(renewed)==1;assert len(seen)==2
 finally:remote.close()

def test_replayed_chunk_does_not_corrupt_verified_media(copies):
 with copies('local'):
  content=b'first-half-second-half';ref=hashlib.sha256(content).hexdigest()+'.png';part=content[:10]
  import base64
  first=sync.receive_chunk(ref,0,len(content),base64.b64encode(part).decode());retry=sync.receive_chunk(ref,0,len(content),base64.b64encode(part).decode());assert first==retry
  sync.receive_chunk(ref,len(part),len(content),base64.b64encode(content[len(part):]).decode());assert sync.media_path(ref).read_bytes()==content

def test_progress_carries_overall_bytes_and_finishes_at_100():
 sync_progress.begin();sync_progress.configure([{'id':'results','label':'Results','direction':'push','files':{'file':{'size':100}}}]);sync_progress.transferred('file',50,'push');value=sync_progress.update('Transferring files',{});assert value['overall_bytes_done']==50 and value['overall_percent']<100
 assert sync_progress.update('Completed',{'complete':True})['overall_percent']==100

def test_black_white_cache_keeps_resolution_and_source_bytes(tmp_path,monkeypatch):
 source=tmp_path/'scan.png';image=Image.new('RGB',(600,800),'white');ImageDraw.Draw(image).ellipse((100,100,130,130),fill='black');image.save(source);before=source.read_bytes();fake=lambda *a,**kw:{'roll':'fixture','roll_complete':True,'answers':{'1':'A'}};monkeypatch.setattr(bw,'evaluate_image',fake)
 result=bw.compact(source,tmp_path/'cache',config_json='{}');assert result.suffix=='.tif' and result.stat().st_size<=200000
 with Image.open(result) as compressed:assert compressed.mode=='1' and compressed.size==(600,800)
 assert source.read_bytes()==before and bw.compact(result,tmp_path/'elsewhere',config_json='{}')==result

def test_unsafe_black_white_conversion_preserves_original(tmp_path,monkeypatch):
 source=tmp_path/'scan.png';Image.new('RGB',(200,300),'white').save(source);counter=[]
 def changed(*args,**kwargs):
  counter.append(1);return {'roll':'fixture','roll_complete':True,'answers':{'1':'A' if len(counter)==1 else 'B'}}
 monkeypatch.setattr(bw,'evaluate_image',changed);assert bw.compact(source,tmp_path/'cache',config_json='{}')==source
 assert json.loads(next((tmp_path/'cache').glob('*.json')).read_text())['preserved_original']
