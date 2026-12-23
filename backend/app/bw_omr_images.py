"""Full-resolution bilevel OMR derivatives with a recognition-preservation gate."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import json,threading
import cv2,numpy as np
from PIL import Image,ImageOps
from .omr.processor import evaluate_image,parse_layout
from .marking import rules_for
LOCK=threading.RLock()
MAX_BYTES=200_000
VERSION='bw-omr-v1'

def compact(source,cache,*,config_json=None,marking_scheme='standard',marking_sections=None,total_questions=0):
 source=Path(source);cache=Path(cache);stat=source.stat()
 with Image.open(source) as image:
  if image.mode=='1' and image.format=='TIFF' and stat.st_size<=MAX_BYTES:return source
 specification=json.dumps([str(source.resolve()),stat.st_size,stat.st_mtime_ns,config_json,marking_scheme,marking_sections,total_questions,VERSION],sort_keys=True)
 key=sha256(specification.encode()).hexdigest();output=cache/(key+'.tif');receipt=cache/(key+'.json')
 with LOCK:
  if receipt.is_file():
   saved=json.loads(receipt.read_text(encoding='utf-8'))
   if saved.get('preserved_original'):return source
   if output.is_file() and output.stat().st_size<=MAX_BYTES:
    with output.open('rb') as stream:valid=sha256(stream.read()).hexdigest()==saved.get('sha256')
    if valid:return output
  with Image.open(source) as opened:gray=ImageOps.exif_transpose(opened).convert('L')
  expected=None;layout=None;multiple=set()
  if config_json is not None:
   layout=parse_layout(config_json);exam=SimpleNamespace(marking_scheme=marking_scheme,marking_sections=marking_sections or [],layout=SimpleNamespace(total_questions=total_questions));multiple={q for q,rule in rules_for(exam).items() if rule.kind=='multiple'}
   original=cv2.imread(str(source),cv2.IMREAD_COLOR)
   if original is None:raise ValueError('The source scan could not be decoded')
   base=evaluate_image(original,layout,multiple_questions=multiple);expected={k:base[k] for k in ('roll','roll_complete','answers')};del original,base
  result=None;used=None
  for threshold in ((180,160,140,200,220) if layout is not None else (180,)):
   image=gray.point(lambda p:255 if p>threshold else 0,mode='1');buffer=BytesIO();image.save(buffer,format='TIFF',compression='group4');encoded=buffer.getvalue()
   if len(encoded)>MAX_BYTES:continue
   if layout is not None:
    decoded=cv2.imdecode(np.frombuffer(encoded,dtype=np.uint8),cv2.IMREAD_COLOR)
    candidate=evaluate_image(decoded,layout,multiple_questions=multiple)
    if {k:candidate[k] for k in ('roll','roll_complete','answers')}!=expected:continue
   result=encoded;used=threshold;break
  now=source.stat()
  if (now.st_size,now.st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):raise ValueError('The source scan changed during compression')
  cache.mkdir(parents=True,exist_ok=True)
  saved={'preserved_original':result is None,'source_bytes':stat.st_size,'threshold':used,'full_resolution':True,'recognition_verified':layout is not None}
  if result is not None:
   temporary=output.with_name(output.name+'.'+uuid4().hex+'.tmp');temporary.write_bytes(result);temporary.replace(output);saved.update(bytes=len(result),sha256=sha256(result).hexdigest())
  temporary=receipt.with_name(receipt.name+'.'+uuid4().hex+'.tmp');temporary.write_text(json.dumps(saved),encoding='utf-8');temporary.replace(receipt)
  return source if result is None else output
