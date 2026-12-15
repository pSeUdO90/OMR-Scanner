"""Authenticated connection to the online question-tagging site."""
import base64,hashlib,hmac,json,os,re,tempfile,time
from pathlib import Path
from typing import Literal
import httpx,ssl,truststore
from fastapi import HTTPException
from .exam_teachers import assigned_teachers
from .database import STORAGE_ROOT
from .models import Exam,Subject
from .teacher_models import Teacher
from .syllabus_models import Curriculum,ExamSyllabus
from .syllabus_service import catalog

CONFIG_PATH=STORAGE_ROOT/'private'/'online-tagging.json'
Site = Literal['production', 'test']
SITE_URLS = {
    'production': 'https://omr.jeeneetprep.in',
    'test': 'https://omrtest.jeeneetprep.in',
}
SYNC_COMPONENTS=('exams','syllabus','teachers')

def config_path(site: Site):
    return CONFIG_PATH if site == 'production' else CONFIG_PATH.with_name('online-tagging-test.json')

def publish_url(site: Site):
    return SITE_URLS[site] + '/publish.php'

def read_config(site: Site='production'):
    try:
        config = json.loads(config_path(site).read_text(encoding='utf-8'))
        if not isinstance(config, dict):
            raise ValueError('Invalid online tagging configuration')
        return config
    except FileNotFoundError:return {}
    except (OSError,ValueError):raise HTTPException(503,'Online tagging configuration could not be read.') from None

def save_config(url,secret,auto_pull=None):
    site = next((name for name in SITE_URLS if publish_url(name) == url), None)
    if site is None:
        raise HTTPException(400,'Choose the live or test tagging website in Settings → Sync.')
    previous=read_config() if site == 'production' else read_config('test')
    secret=secret or previous.get('publish_secret','')
    if len(secret)<32:raise HTTPException(400,'The private publishing secret must contain at least 32 characters.')
    other=read_config('test') if site == 'production' else read_config()
    if secret == other.get('publish_secret'):
        raise HTTPException(400,'Use different publishing secrets for the live and test sites.')
    path=config_path(site)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='online-tagging-',suffix='.tmp')
    try:
        config={'url':url,'publish_secret':secret}
        if site == 'test':
            config['auto_pull']=False
        elif auto_pull is not None or 'auto_pull' in previous:
            config['auto_pull']=previous.get('auto_pull',True) if auto_pull is None else auto_pull
        with os.fdopen(fd,'w',encoding='utf-8') as file:json.dump(config,file)
        os.chmod(name,0o600);os.replace(name,path)
    finally:
        if Path(name).exists():Path(name).unlink()

def configured(config, site: Site='production'):
    secret=config.get('publish_secret')
    return config.get('url') == publish_url(site) and isinstance(secret,str) and len(secret)>=32

def build_catalog(db, *, include_exams=True, include_syllabus=True):
    curricula=db.query(Curriculum).filter(Curriculum.archived.is_(False)).order_by(Curriculum.id).all()
    data={'schema':'gv-omr-online-catalog-v1','subjects':[{'id':s.id,'name':s.name,'code':s.code} for s in db.query(Subject).order_by(Subject.id)]}
    if include_syllabus:
        syllabi=[]
        for c in curricula:
            nodes=[{k:n[k] for k in ('id','subject_id','subject_name','class_name','branch','unit','parent_id','level','name','path')} for n in catalog(db,c.id) if not n['effective_archived']]
            syllabi.append({'id':c.id,'name':c.name,'class_name':c.class_name,'version':c.version,'nodes':nodes})
        data['syllabi']=syllabi
    if include_exams:
        active={c.id for c in curricula};assignments={a.exam_id:a.curriculum_id for a in db.query(ExamSyllabus)}
        exams=[]
        for e in db.query(Exam).order_by(Exam.id):
            cid=assignments.get(e.id)
            if cid is not None and cid not in active:continue
            exams.append({'id':e.id,'name':e.name,'exam_date':e.exam_date.isoformat(),'status':e.status,
                'total_questions':e.layout.total_questions,'syllabus_id':cid,
                'assigned_teacher_emails':[t.login_user.username.strip().lower() for t in assigned_teachers(e) if t.is_active and t.login_user and t.login_user.is_active],
                'subject_maps':[{'subject_id':m.subject_id,'start_q':m.start_q,'end_q':m.end_q} for m in e.subject_maps]})
        data['exams']=exams
    return data

def build_teacher_accounts(db):
    """Private credentials travel only in the signed push, never in catalog downloads."""
    accounts=[];seen=set()
    for teacher in db.query(Teacher).order_by(Teacher.id):
        user=teacher.login_user
        if not user or user.role!='teacher':continue
        email=user.username.strip().lower()
        if email in seen:raise HTTPException(400,'Teacher login emails must be unique before syncing.')
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
            raise HTTPException(400,'Every teacher login must have a valid email before syncing.')
        if not re.fullmatch(r'pbkdf2\$[0-9a-f]{32}\$[0-9a-f]{64}',user.password_hash):
            raise HTTPException(400,'A teacher password format is unsupported. Reset it in OMR before syncing.')
        seen.add(email)
        accounts.append({'id':teacher.id,'name':teacher.name,'email':email,
            'password_hash':user.password_hash,'is_active':bool(teacher.is_active and user.is_active),
            'subject_ids':[teacher.subject_id] if teacher.subject_id else []})
    return accounts

def sign(payload,secret,timestamp=None):
    encoded=base64.b64encode(json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()).decode()
    timestamp=int(time.time()) if timestamp is None else timestamp
    return {'timestamp':timestamp,'payload':encoded,'signature':hmac.new(secret.encode(),f'{timestamp}.{encoded}'.encode(),hashlib.sha256).hexdigest()}

def push_catalog(db, components=SYNC_COMPONENTS, site: Site='production'):
    if not components or len(set(components))!=len(components) or set(components)-set(SYNC_COMPONENTS):
        raise HTTPException(400,'Choose one or more distinct components to sync.')
    config=read_config() if site == 'production' else read_config('test')
    if not configured(config,site):
        raise HTTPException(400,'Configure the publishing URL and private publishing secret in Settings → Sync first.')
    selected=[component for component in SYNC_COMPONENTS if component in components]
    payload={'action':'publish_components','components':selected}
    if 'exams' in selected or 'syllabus' in selected:
        payload['catalog']=build_catalog(db,include_exams='exams' in selected,include_syllabus='syllabus' in selected)
    if 'teachers' in selected:
        payload['teacher_sync']={'schema':'gv-omr-teachers-v1','accounts':build_teacher_accounts(db)}
    envelope=sign(payload,config['publish_secret'])
    # Follow only the configured endpoint without redirects; never forward credentials to another host.
    try:
        with httpx.Client(timeout=90,follow_redirects=False,verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            response=client.post(config['url'],json=envelope)
            if response.status_code==409:
                conflict=response.json()
                if isinstance(conflict,dict) and conflict.get('code')=='syllabus_required':
                    raise HTTPException(409,'Some selected exams use a syllabus that is not online. Select Exams and Syllabus together.')
                if isinstance(conflict,dict) and conflict.get('code')=='exams_required':
                    raise HTTPException(409,'Some online exams still use a syllabus that would be removed. Select Exams and Syllabus together.')
            response.raise_for_status();result=response.json()
            if not isinstance(result,dict) or not result.get('ok'):raise ValueError('Rejected upstream request')
            if result.get('components')!=selected:
                raise ValueError('Hostinger did not confirm the requested components')
            if 'teachers' in selected and (result.get('teacher_sync')!='gv-omr-teachers-v1' or
                                           result.get('teachers')!=len(payload['teacher_sync']['accounts'])):
                raise ValueError('Hostinger did not confirm teacher sync')
    except (httpx.HTTPError,ValueError):
        raise HTTPException(502,'Hostinger did not confirm the sync. Check that the site supports selective sync and that the publishing connection is configured. Local records were not changed.') from None
    counts={'exams':('exams',),'syllabus':('syllabi','concepts'),'teachers':('teachers',)}
    fields=['version','components',*(field for component in selected for field in counts[component])]
    return {field:result[field] for field in fields if field in result}


def fetch_tagging_status():
    config=read_config()
    if not configured(config):raise HTTPException(503,'Online connection not configured.')
    try:
        with httpx.Client(timeout=25,follow_redirects=False,verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            response=client.post(config['url'],json=sign({'action':'tagging_status'},config['publish_secret']))
            response.raise_for_status();result=response.json()
            if not result.get('ok') or not isinstance(result.get('status'),dict):raise ValueError('Invalid status')
            return result['status']
    except (httpx.HTTPError,ValueError):raise HTTPException(502,'Online tagging status unavailable.') from None


def request_tags(client,config,payload):
    try:
        response=client.post(config['url'],json=sign(payload,config['publish_secret']))
        if response.status_code==400 and response.json().get('error')=='Unknown sync operation.':
            raise HTTPException(502,'Update the Hostinger tagging site before pulling online tags.')
        response.raise_for_status()
        result=response.json()
        if not isinstance(result,dict) or result.get('ok') is not True:
            raise ValueError('Invalid response')
        return result
    except (httpx.HTTPError,ValueError,AttributeError):
        raise HTTPException(502,'Could not pull online tags. Check the Hostinger connection.') from None
