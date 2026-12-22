"""Syllabus Studio compatibility API backed by the full OMR application's records."""
import copy,hashlib,json,secrets,uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends,HTTPException,Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import AppUser,Subject,UserSession
from ..academic import AcademicClass,AcademicSection,lock_for_change
from ..academic_models import AcademicDocument,AcademicReceipt
from ..teacher_models import Teacher,TeacherAssignment
from ..security import get_current_user,create_session
from ..online_tagging import build_catalog
from ..syllabus_service import question_mapping
from .question_mapping import Batch,Entry,save_batch
from . import auth
router=APIRouter(prefix='/api/academic-studio',tags=['shared syllabus studio'])

def reject(message,status=400):raise HTTPException(status,message)
def token_for(request):
 header=request.headers.get('authorization','')
 return header.split(' ',1)[1] if header.lower().startswith('bearer ') else request.cookies.get('omr_token','')
def csrf_for(request):return hashlib.sha256(('academic-studio:'+token_for(request)).encode()).hexdigest()
def person(db,user):
 profile=db.query(Teacher).filter_by(user_id=user.id,is_active=True).first()
 return {'id':user.id,'username':user.username,'email':(profile.email if profile else '') or user.username,'name':user.display_name or user.username,'role':user.role,'subject_ids':[user.teacher_subject_id] if user.teacher_subject_id else []}
def roster(db):
 rows=[]
 for t in db.query(Teacher).filter_by(is_active=True):
  if not t.login_user or not t.login_user.is_active or not t.subject:continue
  sections=[]
  for a in t.assignments:
   choices=[a.academic_section] if a.academic_section else db.query(AcademicSection).filter_by(class_id=a.class_id).all()
   sections.extend(a.academic_class.name+'-'+s.name for s in choices if s)
  rows.append({'id':t.id,'name':t.name,'email':t.email or t.login_user.username,'subject':t.subject.name,'sections':sorted(set(sections)),'source':'gv-omr','sourceTeacherId':t.user_id})
 return rows
def catalog_for(db,user):
 catalog=build_catalog(db);catalog['classes']=[c.name for c in db.query(AcademicClass)]
 catalog['sections']=[{'id':s.id,'class_name':db.get(AcademicClass,s.class_id).name,'name':s.name} for s in db.query(AcademicSection) if s.class_id]
 allowed={s.id for s in db.query(Subject)} if user.role=='admin' else {user.teacher_subject_id}
 if user.role!='admin':
  catalog['exams']=[e for e in catalog['exams'] if user.username.lower() in e['assigned_teacher_emails']]
  for syllabus in catalog['syllabi']:syllabus['nodes']=[n for n in syllabus['nodes'] if n['subject_id'] in allowed]
 else:catalog['teachers']=[person(db,u) for u in db.query(AppUser).filter(AppUser.is_active.is_(True),AppUser.role!='student')]
 catalog['version']=hashlib.sha256(json.dumps(catalog,sort_keys=True).encode()).hexdigest()
 return catalog,allowed

def canonical_state(db,state):
 s=copy.deepcopy(state or {'rows':[],'entries':[],'master':{},'sectionBoards':{},'sectionCampuses':{},'campusTimings':{'GOV':{'start':'08:00','end':'16:00'},'HP':{'start':'08:00','end':'16:00'}}})
 for field in ('master','sectionBoards','sectionCampuses','campusTimings','sharedSections','sharedSubjects'):
  if not isinstance(s.get(field),dict):s[field]={}
 for campus in ('GOV','HP'):s['campusTimings'].setdefault(campus,{'start':'08:00','end':'16:00'})
 if not isinstance(s['master'].get('allocations'),dict):s['master']['allocations']={}
 s['teachers']=roster(db);m=s.setdefault('master',{});m.setdefault('sessions',['2026-2027']);m.setdefault('boards',['CBSE','CHSE','BSE']);m.setdefault('allocations',{})
 m['classes']=[c.name for c in db.query(AcademicClass)];m['sections']=[{'className':db.get(AcademicClass,x.class_id).name,'name':x.name} for x in db.query(AcademicSection) if x.class_id]
 previous={x['name']:x for x in m.get('subjects',[])};m['subjects']=[{**previous.get(x.name,{}),'name':x.name,'short':x.code or x.name[:6],'sourceId':x.id} for x in db.query(Subject)]
 # Keep names synchronized through stable shared record IDs, including renames.
 current_sections={str(x.id):db.get(AcademicClass,x.class_id).name+'-'+x.name for x in db.query(AcademicSection) if x.class_id}
 current_subjects={str(x.id):x.name for x in db.query(Subject)}
 section_renames={old:current_sections[id] for id,old in s.get('sharedSections',{}).items() if id in current_sections}
 subject_renames={old:current_subjects[id] for id,old in s.get('sharedSubjects',{}).items() if id in current_subjects}
 by_section={value:int(id) for id,value in current_sections.items()};by_subject={value:int(id) for id,value in current_subjects.items()}
 for row in s.get('rows',[])+s.get('entries',[]):
  row['section']=current_sections.get(str(row.get('shared_section_id')),section_renames.get(row.get('section'),row.get('section')))
  row['subject']=current_subjects.get(str(row.get('shared_subject_id')),subject_renames.get(row.get('subject'),row.get('subject')))
  if row['section'] in by_section:row['shared_section_id']=by_section[row['section']]
  if row['subject'] in by_subject:row['shared_subject_id']=by_subject[row['subject']]
 m['allocations']={section_renames.get(sec,sec):[{**a,'subject':subject_renames.get(a['subject'],a['subject'])} for a in allocations] for sec,allocations in m['allocations'].items()}
 for key in ('sectionBoards','sectionCampuses'):s[key]={section_renames.get(sec,sec):value for sec,value in s.get(key,{}).items()}
 s['sharedSections']=current_sections;s['sharedSubjects']=current_subjects
 return s

def shared_allocations(db,old,new):
 """Changes in Studio allocations update the same teacher assignment records as OMR."""
 before=(old or {}).get('master',{}).get('allocations',{});after=new['master']['allocations']
 sections={db.get(AcademicClass,x.class_id).name+'-'+x.name:x for x in db.query(AcademicSection) if x.class_id}
 subjects={x.name:x.id for x in db.query(Subject)}
 for key in set(before)|set(after):
  if before.get(key,[])==after.get(key,[]):continue
  section=sections.get(key)
  if not section:reject('Create the shared class and section in Master before making allocations')
  desired={}
  for allocation in after.get(key,[]):
   subject=allocation.get('subject');ids=allocation.get('teacherIds',[allocation.get('teacherId')]);ids=[id for id in ids if id is not None]
   if subject not in subjects:reject('Choose a shared subject from Master')
   for id in ids:
    teacher=db.get(Teacher,id)
    if not teacher or not teacher.is_active or teacher.subject_id!=subjects[subject]:reject('Choose an active teacher for the selected subject')
   desired[subject]=set(ids)
  affected=set(desired)|{a['subject'] for a in before.get(key,[])}
  for teacher in db.query(Teacher).filter(Teacher.subject_id.in_([subjects[x] for x in affected if x in subjects])):
   assignments=db.query(TeacherAssignment).filter_by(teacher_id=teacher.id,class_id=section.class_id).all()
   whole=next((a for a in assignments if a.section_id is None),None)
   if whole:
    db.delete(whole);db.flush();known={a.section_id for a in assignments if a.section_id is not None}
    for member in db.query(AcademicSection).filter_by(class_id=section.class_id):
     if member.id not in known:db.add(TeacherAssignment(teacher_id=teacher.id,class_id=section.class_id,section_id=member.id))
    db.flush()
   existing=db.query(TeacherAssignment).filter_by(teacher_id=teacher.id,class_id=section.class_id,section_id=section.id).first()
   selected=teacher.id in desired.get(teacher.subject.name,set())
   if existing and not selected:db.delete(existing)
   if selected and not existing:db.add(TeacherAssignment(teacher_id=teacher.id,class_id=section.class_id,section_id=section.id))
 db.flush()

def scope(db,state,user):
 s=canonical_state(db,state)
 if user.role=='admin':return s
 own=[t for t in s['teachers'] if t['sourceTeacherId']==user.id]
 allowed=set()
 for t in own:
  for sec in t['sections']:
   for a in s['master']['allocations'].get(sec,[]):
    if a['subject']==t['subject'] and t['id'] in a.get('teacherIds',[a.get('teacherId')]):allowed.add((sec,t['subject']))
 s['teachers']=own;s['rows']=[r for r in s['rows'] if (r['section'],r['subject']) in allowed]
 names={t['name'] for t in own};s['entries']=[e for e in s['entries'] if (e['section'],e['subject']) in allowed and (e.get('user_id')==user.id or e.get('teacher') in names)]
 s['master']['allocations']={sec:[a for a in values if (sec,a['subject']) in allowed] for sec,values in s['master']['allocations'].items()}
 s.pop('deletedTeachers',None);s.pop('deletedMaster',None);return s

def preview_state(state):
 groups={}
 for row in state.get('rows',[]):
  key=(row.get('section',''),row.get('subject',''),row.get('chapter',''));entry=groups.setdefault(key,{'completed':True,'started':False})
  entry['completed']=entry['completed'] and row.get('status')=='Completed';entry['started']=entry['started'] or row.get('status')!='Pending'
 sections={}
 for (section,subject,chapter),status in groups.items():
  counts=sections.setdefault(section,{}).setdefault(subject,{'completed':0,'running':0,'pending':0,'total':0});counts['total']+=1
  counts['completed' if status['completed'] else 'running' if status['started'] else 'pending']+=1
 for section,allocations in state.get('master',{}).get('allocations',{}).items():
  for allocation in allocations:sections.setdefault(section,{}).setdefault(allocation['subject'],{'completed':0,'running':0,'pending':0,'total':0})
 return {'sections':[{'name':section,'subjects':[{'name':subject,**counts} for subject,counts in sorted(subjects.items())]} for section,subjects in sorted(sections.items())],'topics':len(state.get('rows',[])),'entries':len(state.get('entries',[]))}

def document(db):
 row=db.get(AcademicDocument,'studio')
 return row,(json.loads(row.body) if row else None)
def require_staff(user):
 if user.role not in ('admin','teacher'):reject('Staff access required',403)
def require_admin(user):
 if user.role!='admin':reject('Administrator access required',403)
def require_csrf(request):
 origin=request.headers.get('origin','')
 expected='https://academic.jeeneetprep.in'
 if not secrets.compare_digest(request.headers.get('x-csrf-token',''),csrf_for(request)) or origin not in (expected,'http://127.0.0.1:5185','http://127.0.0.1:5182'):reject('Reload and sign in again',403)

def write_document(db,row,state):
 if not row:row=AcademicDocument(name='studio',revision=0);db.add(row)
 row.revision+=1;row.body=json.dumps(state,ensure_ascii=False);db.flush();return row

@router.api_route('',methods=['GET','POST'])
async def studio(request:Request,db:Session=Depends(get_db)):
 action=request.query_params.get('action','');body=await request.json() if request.method=='POST' else {}
 if action=='login' and request.method=='POST':
  result=auth.login(auth.LoginIn(username=body.get('username') or body.get('email',''),password=body.get('password','')),db)
  response=JSONResponse({'ok':True,'role':result['user'].role,'token':result['token']})
  response.set_cookie('omr_token',result['token'],secure=request.headers.get('origin','').startswith('https:'),samesite='strict');return response
 user=get_current_user(request,db);require_staff(user)
 if request.query_params.get('route')=='admin' and action!='logout':require_admin(user)
 if request.method=='POST':require_csrf(request)
 if request.method=='GET' and action in ('bootstrap','preview','state','topics'):
  from .. import studio_reads
  return await run_in_threadpool(studio_reads.response,db,user,action,dict(request.query_params),csrf_for(request))
 if action=='logout' and request.method=='POST':
  db.query(UserSession).filter_by(token=token_for(request)).delete();db.commit();response=JSONResponse({'ok':True});response.delete_cookie('omr_token');return response
 if action=='users' and request.method=='GET':
  require_admin(user);return {'ok':True,'users':[{**person(db,u),'locked':u.id==user.id} for u in db.query(AppUser)]}
 if action=='set-role' and request.method=='POST':
  require_admin(user);target=db.query(AppUser).filter_by(username=body.get('email','')).first()
  if not target:
   profile=db.query(Teacher).filter_by(email=body.get('email','')).first();target=profile.login_user if profile else None
  if not target or target.id==user.id:reject('Choose another existing account')
  role='user' if body.get('role')=='operator' else body.get('role')
  auth.update_user(target.id,auth.UserIn(username=target.username,display_name=target.display_name,role=role,teacher_subject_id=target.teacher_subject_id if role=='teacher' else None,is_active=target.is_active),user,db)
  return {'ok':True}
 if action=='save-state' and request.method=='POST':
  require_admin(user);state=body.get('state')
  if isinstance(state,dict) and state.get('__partial_workspace'):reject('Load the complete workspace before saving. Partial topic pages cannot replace planning data.',409)
  if not isinstance(state,dict) or any(not isinstance(state.get(k),list) for k in ('rows','entries','teachers')) or not isinstance(state.get('master'),dict):reject('Invalid Studio state')
  lock_for_change(db);row,previous=document(db)
  if body.get('revision')!=(row.revision if row else 0):reject('Another user changed the workspace. Reload before saving.',409)
  canonical=canonical_state(db,state);shared_allocations(db,canonical_state(db,previous) if previous else None,canonical);row=write_document(db,row,canonical_state(db,canonical));db.commit();return {'ok':True,'revision':row.revision}
 if action=='submit-progress' and request.method=='POST':
  if user.role!='teacher':reject('Teacher access required',403)
  lock_for_change(db);row,state=document(db)
  if not state:reject('Administrator setup is required',409)
  allowed=scope(db,state,user);topic=next((r for r in allowed['rows'] if str(r['id'])==str(body.get('row_id'))),None)
  if not topic:reject('This topic is not assigned to you',403)
  try:uuid.UUID(body.get('submission_id',''))
  except (ValueError,TypeError,AttributeError):reject('Invalid submission ID')
  date=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
  if body.get('date')!=date:reject('Progress must be entered for today')
  period=body.get('period');duration=body.get('durationHours');status=body.get('status')
  if type(period)is not int or not 1<=period<=24 or type(duration)is not int or duration not in (1,2) or status not in ('Pending','Running','Completed'):reject('Choose a valid period and status')
  for e in state['entries']:
   if e.get('submission_id')==body['submission_id'] and e.get('user_id')==user.id:return {'ok':True,'duplicate':True}
   if e.get('user_id')==user.id and e['date']==date and period<int(e['period'])+int(e.get('durationHours',1)) and period+duration>int(e['period']):reject('These periods already have a submission',409)
  campus=state.get('sectionCampuses',{}).get(topic['section'],'GOV');timing=state.get('campusTimings',{}).get(campus,{'start':'08:00','end':'16:00'})
  def minutes(value):h,m=map(int,value.split(':'));return h*60+m
  if period+duration-1>(minutes(timing['end'])-minutes(timing['start']))//60:reject('These periods do not fit the class timings')
  entry={k:topic[k] for k in ('section','subject','chapter','topic','subtopic')};entry.update(id=body['submission_id'],submission_id=body['submission_id'],user_id=user.id,teacher=user.display_name or user.username,date=date,period=str(period),durationHours=duration,status=status,remarks=str(body.get('remarks',''))[:1500],campus=campus)
  state['entries'].insert(0,entry)
  for r in state['rows']:
   if r['id']==topic['id']:r['status']=status
  write_document(db,row,state);db.commit();return {'ok':True}
 reject('Unknown action or method',404)

@router.api_route('/collector',methods=['GET','POST'])
async def collector(request:Request,db:Session=Depends(get_db)):
 user=get_current_user(request,db);require_staff(user);action=request.query_params.get('action')
 if action=='bootstrap' and request.method=='GET':
  from .. import studio_reads
  return await run_in_threadpool(studio_reads.collector_bootstrap,db,user,csrf_for(request))
 catalog,subjects=catalog_for(db,user)
 if request.method!='POST':reject('Method not allowed',405)
 require_csrf(request);body=await request.json();exam=next((e for e in catalog['exams'] if e['id']==body.get('exam_id')),None)
 if not exam:reject('Choose an allotted exam',403)
 sid=body.get('syllabus_id');syllabus=next((s for s in catalog['syllabi'] if s['id']==sid),None)
 if not syllabus or (exam['syllabus_id'] and exam['syllabus_id']!=sid):reject('Choose the exam syllabus',403)
 allowed={q for m in exam['subject_maps'] if m['subject_id'] in subjects for q in range(m['start_q'],m['end_q']+1)}
 mapping=question_mapping(db,exam['id'])
 if action=='load':return {'ok':True,'revision':mapping['revision'],'questions':[q for q in mapping['questions'] if q['question_no'] in allowed]}
 if action!='save':reject('Unknown collector action',404)
 if body.get('catalog_version')!=catalog['version']:reject('The syllabus catalog changed. Reload before saving.',409)
 questions=body.get('questions')
 if not isinstance(questions,list) or not 1<=len(questions)<=300:reject('Save between 1 and 300 questions')
 for q in questions:
  if type(q.get('question_no'))is not int or q['question_no'] not in allowed:reject('Question is outside your subject',403)
  if q.get('suggestion'):reject('Submit missing concepts through the full OMR question tagging workflow')
 try:submission=str(uuid.UUID(body.get('submission_id','')))
 except (ValueError,TypeError,AttributeError):reject('Invalid submission ID')
 digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest();previous=db.get(AcademicReceipt,submission)
 if previous:
  if previous.user_id!=user.id or previous.digest!=digest:reject('Submission ID conflict',409)
  return json.loads(previous.body)
 try:entries=[Entry(**{k:v for k,v in q.items() if k in Entry.model_fields}) for q in questions]
 except ValidationError:reject('Invalid question values or note (maximum 1000 characters)')
 result=save_batch(db,exam['id'],Batch(curriculum_id=sid,expected_revision=body.get('expected_revision'),questions=entries),user.id,source='academic',commit=False)
 response={'ok':True,'revision':body['expected_revision']+1,'receipt':submission};db.add(AcademicReceipt(id=submission,user_id=user.id,digest=digest,body=json.dumps(response)));db.commit();return response
