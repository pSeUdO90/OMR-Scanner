"""Owner-initiated, one-way publication of non-student exam/syllabus metadata."""
import base64,hashlib,hmac,json,os,re,tempfile,time
from pathlib import Path
import httpx,ssl,truststore
from fastapi import HTTPException
from .exam_teachers import assigned_teachers
from .database import STORAGE_ROOT
from .models import Exam,Subject
from .syllabus_models import Curriculum,ExamSyllabus
from .syllabus_service import catalog

CONFIG_PATH=STORAGE_ROOT/'private'/'online-tagging.json'
URL_PATTERN=r'https://omr\.jeeneetprep\.in/publish\.php'

def read_config():
    try:return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except FileNotFoundError:return {}
    except (OSError,ValueError):raise HTTPException(503,'Online tagging configuration could not be read.') from None

def save_config(url,secret):
    if not re.fullmatch(URL_PATTERN,url):raise HTTPException(400,'Use https://omr.jeeneetprep.in/publish.php.')
    previous=read_config();secret=secret or previous.get('publish_secret','')
    if len(secret)<32:raise HTTPException(400,'The private publishing secret must contain at least 32 characters.')
    CONFIG_PATH.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=CONFIG_PATH.parent,prefix='online-tagging-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as file:json.dump({'url':url,'publish_secret':secret},file)
        os.chmod(name,0o600);os.replace(name,CONFIG_PATH)
    finally:
        if Path(name).exists():Path(name).unlink()

def build_catalog(db):
    curricula=db.query(Curriculum).filter(Curriculum.archived.is_(False)).order_by(Curriculum.id).all()
    syllabi=[]
    for c in curricula:
        nodes=[{k:n[k] for k in ('id','subject_id','subject_name','class_name','branch','unit','parent_id','level','name','path')} for n in catalog(db,c.id) if not n['effective_archived']]
        syllabi.append({'id':c.id,'name':c.name,'class_name':c.class_name,'version':c.version,'nodes':nodes})
    active={c.id for c in curricula};assignments={a.exam_id:a.curriculum_id for a in db.query(ExamSyllabus)}
    exams=[]
    for e in db.query(Exam).order_by(Exam.id):
        cid=assignments.get(e.id)
        if cid is not None and cid not in active:continue
        exams.append({'id':e.id,'name':e.name,'exam_date':e.exam_date.isoformat(),'status':e.status,
            'total_questions':e.layout.total_questions,'syllabus_id':cid,
            'assigned_teacher_emails':[t.login_user.username.lower() for t in assigned_teachers(e) if t.is_active and t.login_user and t.login_user.is_active],
            'subject_maps':[{'subject_id':m.subject_id,'start_q':m.start_q,'end_q':m.end_q} for m in e.subject_maps]})
    return {'schema':'gv-omr-online-catalog-v1','subjects':[{'id':s.id,'name':s.name,'code':s.code} for s in db.query(Subject).order_by(Subject.id)],'syllabi':syllabi,'exams':exams}

def sign(payload,secret,timestamp=None):
    encoded=base64.b64encode(json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()).decode()
    timestamp=int(time.time()) if timestamp is None else timestamp
    return {'timestamp':timestamp,'payload':encoded,'signature':hmac.new(secret.encode(),f'{timestamp}.{encoded}'.encode(),hashlib.sha256).hexdigest()}

def push_catalog(db):
    config=read_config()
    if not re.fullmatch(URL_PATTERN,config.get('url','')) or len(config.get('publish_secret',''))<32:
        raise HTTPException(400,'Configure the Hostinger publishing URL and private publishing secret in Settings first.')
    data=build_catalog(db);envelope=sign({'action':'publish_catalog','catalog':data},config['publish_secret'])
    # Follow only the configured endpoint without redirects; never forward credentials to another host.
    try:
        with httpx.Client(timeout=90,follow_redirects=False,verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            response=client.post(config['url'],json=envelope)
            response.raise_for_status();result=response.json()
            if not isinstance(result,dict) or not result.get('ok'):raise ValueError('Rejected upstream request')
    except (httpx.HTTPError,ValueError):
        raise HTTPException(502,'Hostinger did not confirm the push. Check the publishing URL, secret, and private storage configuration. Your local records were not changed.') from None
    return {k:result[k] for k in ('version','exams','syllabi','concepts','spreadsheet_url') if k in result}


def fetch_tagging_status():
    config=read_config()
    if not re.fullmatch(URL_PATTERN,config.get('url','')):raise HTTPException(503,'Online connection not configured.')
    try:
        with httpx.Client(timeout=25,follow_redirects=False,verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            response=client.post(config['url'],json=sign({'action':'tagging_status'},config['publish_secret']))
            response.raise_for_status();result=response.json()
            if not result.get('ok') or not isinstance(result.get('status'),dict):raise ValueError('Invalid status')
            return result['status']
    except (httpx.HTTPError,ValueError):raise HTTPException(502,'Online tagging status unavailable.') from None
