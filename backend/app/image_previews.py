"""Bounded web derivatives. Original scans are never overwritten."""
from contextvars import ContextVar
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4
import threading
from PIL import Image,ImageOps

MAX_BYTES=200_000
PROFILE='bw-omr-v1'
PROFILES=('original',PROFILE)
CURRENT=ContextVar('academic_media_policy',default='original')
LOCK=threading.RLock()

def browser_image(source,cache):
 """Return a full-resolution PNG for TIFF content, regardless of filename."""
 source=Path(source);cache=Path(cache)
 stat=source.stat()
 with source.open('rb') as stream:signature=stream.read(4)
 if signature not in (b'II\x2a\x00',b'MM\x00\x2a',b'II\x2b\x00',b'MM\x00\x2b'):return source
 identity=sha256((str(source.resolve())+':'+str(stat.st_size)+':'+str(stat.st_mtime_ns)+':browser-png-v1').encode()).hexdigest()
 output=cache/(identity+'.png')
 with LOCK:
  if output.is_file():return output
  with Image.open(source) as opened:
   image=ImageOps.exif_transpose(opened).convert('RGB')
   cache.mkdir(parents=True,exist_ok=True)
   temporary=output.with_name(output.name+'.'+uuid4().hex+'.tmp')
   try:
    image.save(temporary,format='PNG')
    after=source.stat()
    if (after.st_size,after.st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):raise ValueError('Source changed during preview generation')
    temporary.replace(output)
   finally:temporary.unlink(missing_ok=True)
 return output

@contextmanager
def policy(value):
 if value not in PROFILES:raise ValueError('Unsupported media policy')
 token=CURRENT.set(value)
 try:yield
 finally:CURRENT.reset(token)

def compact_image(source,cache):
 source=Path(source);cache=Path(cache)
 # Already-generated derivatives remain byte-for-byte stable on a return sync.
 if source.suffix.lower()=='.webp' and source.stat().st_size<=MAX_BYTES:
  with Image.open(source) as image:
   if image.format=='WEBP' and max(image.size)<=2200:return source
 stat=source.stat();identity=sha256((str(source.resolve())+':'+str(stat.st_size)+':'+str(stat.st_mtime_ns)+':'+PROFILE).encode()).hexdigest()
 output=cache/(identity+'.webp')
 with LOCK:
  if output.is_file() and output.stat().st_size<=MAX_BYTES:return output
  with Image.open(source) as opened:
   image=ImageOps.exif_transpose(opened)
   if image.mode in ('RGBA','LA') or 'transparency' in image.info:
    rgba=image.convert('RGBA');white=Image.new('RGBA',rgba.size,'white');white.alpha_composite(rgba);image=white.convert('RGB')
   else:image=image.convert('RGB')
   image.thumbnail((2200,2200),Image.Resampling.LANCZOS)
   result=None
   for edge in (2200,1800,1500,1200,960,720,540,360,240,120):
    candidate=image.copy();candidate.thumbnail((edge,edge),Image.Resampling.LANCZOS)
    for quality in (82,70,58,45):
     buffer=BytesIO();candidate.save(buffer,format='WEBP',quality=quality,method=4)
     if buffer.tell()<=MAX_BYTES:result=buffer.getvalue();break
    if result is not None:break
   if result is None:raise ValueError('Could not create a preview below 200 KB')
  # Refuse a derivative if its source changed while being decoded.
  after=source.stat()
  if (after.st_size,after.st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):raise ValueError('The source image changed; retry the preview')
  cache.mkdir(parents=True,exist_ok=True);temporary=output.with_name(output.name+'.'+uuid4().hex+'.tmp')
  temporary.write_bytes(result);temporary.replace(output)
  return output
