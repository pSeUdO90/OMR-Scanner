"""Run the licensed OMR app privately and carry its HTTP requests over outbound HTTPS."""
from __future__ import annotations
import base64,gzip,hashlib,json,logging,logging.handlers,os,secrets,sys,threading,time,urllib.request,urllib.error
from pathlib import Path
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import httpx
LOG=logging.getLogger('academic-bridge')

class Relay:
 def __init__(self,settings):
  self.settings=settings;self.remote='https://academic.jeeneetprep.in/connection/academic-rpc.php';self.local='http://127.0.0.1:'+str(settings.get('port',5185));self.stop=threading.Event()
  worker=json.loads(Path(settings['worker_config']).read_text(encoding='utf-8-sig'));self.token=worker['token']
  if worker['endpoint']!='https://academic.jeeneetprep.in/studio-v2/api.php':raise ValueError('Unexpected academic worker endpoint')
  key=HKDF(algorithm=hashes.SHA256(),length=32,salt=b'',info=b'academic-http-bridge-v1').derive(hashlib.sha256(self.token.encode()).digest());self.aead=AESGCM(key)
  self.client=httpx.Client(trust_env=False,follow_redirects=False,timeout=15)
 def api(self,action,data=None):
  # httpx.Client supports concurrent requests. Claim polling can wait several
  # seconds, so keep heartbeats independent instead of queueing them behind a
  # long-poll claim.
  response=self.client.post(self.remote+'?bridge='+action,json=data or {},headers={'Authorization':'Bearer '+self.token})
  response.raise_for_status();return response.json()

 def keepalive(self):
  while not self.stop.wait(10):
   try:self.api('worker-heartbeat')
   except Exception:LOG.warning('Academic worker heartbeat failed; the website may briefly report the computer offline')
 def seal(self,value,id,direction):
  nonce=secrets.token_bytes(12);raw=gzip.compress(json.dumps(value,separators=(',',':')).encode(),compresslevel=3)
  return base64.b64encode(nonce+self.aead.encrypt(nonce,raw,(id+':'+direction).encode())).decode()
 def open(self,value,id,direction):
  raw=base64.b64decode(value,validate=True);plain=self.aead.decrypt(raw[:12],raw[12:],(id+':'+direction).encode());return json.loads(gzip.decompress(plain))
 def process(self,item,lease):
  id=item['id'];request=self.open(item['payload'],id,'request');target=request['target']
  if not target.startswith('/api/') or any(x in target for x in ('\r','\n','\\')):raise ValueError('Invalid local API target')
  finished=threading.Event()
  def heartbeat():
   while not finished.wait(15):
    try:self.api('heartbeat',{'id':id,'lease':lease})
    except Exception:LOG.warning('A request heartbeat failed; do not repeat an uncertain action.')
  thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
  try:
   with httpx.Client(trust_env=False,follow_redirects=False,timeout=3600) as local:
    response=local.request(request['method'],self.local+target,headers=request['headers'],content=base64.b64decode(request['body'],validate=True))
    value={'status':response.status_code,'headers':list(response.headers.multi_items()),'body':base64.b64encode(response.content).decode()}
   self.api('complete',{'id':id,'lease':lease,'result':self.seal(value,id,'response')})
  finally:finished.set();thread.join(timeout=1)
 def run(self):
  # Do not lease an online action while Uvicorn is still starting. A refused
  # local connection after leasing must otherwise wait for failure review.
  while not self.stop.is_set():
   try:
    with httpx.Client(trust_env=False,timeout=3) as local:
     if local.get(self.local+'/api/ready').is_success:break
   except httpx.HTTPError:pass
   self.stop.wait(.5)
  while not self.stop.is_set():
   try:
    data=self.api('claim');item=data.get('request')
    if item:self.process(item,data['lease'])
   except Exception as error:
    LOG.warning('Academic connection retry: %s',type(error).__name__);self.stop.wait(3)

def main():
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,required=True);args=parser.parse_args()
 settings=json.loads(args.config.read_text(encoding='utf-8-sig'));root=Path(__file__).resolve().parents[1];data=Path(settings['data_dir']).resolve()
 if not (data/'database/omr.db').is_file():raise RuntimeError('Shared academic database is missing; no replacement was created')
 import msvcrt
 lock=(data/'.academic-server.lock').open('a+b');lock.seek(0,2)
 if lock.tell()==0:lock.write(b'0');lock.flush()
 lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
 os.environ.update(ACADEMIC_SUITE='1',OMR_DATA_DIR=str(data/'database'),OMR_UPLOAD_DIR=str(data/'uploads'),OMR_STORAGE_ROOT=str(data),PYTHONDONTWRITEBYTECODE='1')
 reset=settings.get('factory_reset',{})
 if reset.get('enabled'):
  os.environ.update(ACADEMIC_FACTORY_RESET_ENABLED='1',ACADEMIC_RESET_OWNER_ID=str(reset['owner_id']),ACADEMIC_RESET_EMAIL=reset['email'],ACADEMIC_RESET_DATA_DIR=str(data),ACADEMIC_RESET_WORKER_CONFIG=settings['worker_config'])
 recovery=settings.get('password_recovery',{})
 if recovery.get('enabled'):
  os.environ.update(ACADEMIC_PASSWORD_RECOVERY_ENABLED='1',ACADEMIC_PASSWORD_RECOVERY_DATA_DIR=str(data),ACADEMIC_RESET_OWNER_ID=str(recovery['owner_id']),ACADEMIC_RESET_EMAIL=recovery['email'],ACADEMIC_RESET_WORKER_CONFIG=settings['worker_config'])
 backend=Path(settings.get('backend_root',root/'backend')).resolve()
 if not backend.is_relative_to(root.resolve()):raise RuntimeError('Academic backend must stay inside the academic workspace')
 if settings.get('preserve_existing_data'):os.environ['ACADEMIC_PRESERVE_DATA']='1'
 sys.path.insert(0,str(backend))
 import uvicorn
 from app import machine_license
 machine_license.require_licensed_machine(force=True)
 logging.basicConfig(level=logging.WARNING,handlers=[logging.handlers.RotatingFileHandler(root/'academic-server.log',maxBytes=5*1024*1024,backupCount=3,encoding='utf-8')],format='%(asctime)s %(levelname)s %(message)s',force=True)
 relay=Relay(settings)
 threading.Thread(target=relay.keepalive,daemon=True,name='academic-worker-heartbeat').start()
 for _ in range(2):threading.Thread(target=relay.run,daemon=True).start()
 try:uvicorn.run('app.main:app',host='127.0.0.1',port=settings.get('port',5185),proxy_headers=True,forwarded_allow_ips='127.0.0.1',access_log=False,log_level='warning',log_config=None)
 finally:relay.stop.set()
if __name__=='__main__':main()
