"""Build pending Studio plans from shared curricula and actual teacher allocations."""
import copy,json
from uuid import uuid5,NAMESPACE_URL

def key(row):return tuple(str(row.get(k,'')).strip().casefold() for k in ('section','subject','chapter','topic','subtopic'))

def populate(db,state):
 value=copy.deepcopy(state)
 if not isinstance(value.get('rows'),list) or not isinstance(value.get('entries'),list):raise ValueError('Studio rows and entries must be lists')
 master=value.setdefault('master',{});previous=master.get('allocations',{});subjects=dict(db.execute('SELECT id,name FROM subjects'))
 sections=[dict(zip(('id','class_id','class_name','name'),r)) for r in db.execute('SELECT s.id,s.class_id,c.name,s.name FROM academic_sections s JOIN academic_classes c ON c.id=s.class_id ORDER BY c.id,s.id')]
 teachers={r[0]:r[1] for r in db.execute("SELECT t.id,t.subject_id FROM teachers t JOIN app_users u ON u.id=t.user_id WHERE t.is_active=1 AND u.is_active=1 AND u.role='teacher'")}
 assignments=db.execute('SELECT teacher_id,class_id,section_id FROM teacher_assignments').fetchall();allocations={};assigned={}
 for section in sections:
  label=section['class_name']+'-'+section['name'];by_subject={}
  for teacher,class_id,section_id in assignments:
   sid=teachers.get(teacher)
   if sid not in subjects or class_id!=section['class_id'] or section_id not in (None,section['id']):continue
   by_subject.setdefault(sid,set()).add(teacher)
  if by_subject:
   existing={a['subject']:a for a in previous.get(label,[]) if isinstance(a,dict) and 'subject' in a}
   allocations[label]=[{**existing.get(subjects[sid],{}),'subject':subjects[sid],'teacherId':min(ids),'teacherIds':sorted(ids)} for sid,ids in sorted(by_subject.items())]
  assigned[section['id']]=set(by_subject)
 master['allocations']=allocations
 columns=('id','curriculum_id','subject_id','parent_id','level','name','class_name')
 nodes=[dict(zip(columns,r)) for r in db.execute('SELECT '+','.join(columns)+' FROM syllabus_nodes ORDER BY curriculum_id,id')]
 children={}
 for node in nodes:children.setdefault(node['parent_id'],[]).append(node)
 existing={key(row) for row in value['rows']};added=0;duplicates=0;per_section={};missing=[]
 for section in sections:
  label=section['class_name']+'-'+section['name'];count=0
  for chapter in nodes:
   if chapter['level']!='chapter' or chapter['subject_id'] not in assigned[section['id']]:continue
   class_name=str(chapter['class_name'] or '').strip();target=section['class_name'].strip()
   if class_name and class_name!=target and not (target.upper()=='DROPPER' and class_name in ('11','12')):continue
   topics=[n for n in children.get(chapter['id'],[]) if n['level']=='topic'] or [None]
   for topic in topics:
    leaves=([n for n in children.get(topic['id'],[]) if n['level']=='subtopic'] if topic else []) or [None]
    for leaf in leaves:
     row={'section':label,'subject':subjects[chapter['subject_id']],'chapter':chapter['name'],'topic':topic['name'] if topic else 'Whole Chapter','subtopic':leaf['name'] if leaf else 'Whole Topic'}
     identity=key(row)
     if identity in existing:duplicates+=1;continue
     row.update(id=str(uuid5(NAMESPACE_URL,'academic-plan:'+json.dumps(identity))),status='Pending',source='gv-omr',sourceSyllabusId=chapter['curriculum_id'],sourceChapterId=chapter['id'],sourceTopicId=topic['id'] if topic else None,sourceSubtopicId=leaf['id'] if leaf else None,shared_section_id=section['id'],shared_subject_id=chapter['subject_id'],chapterPeriods=None,topicPeriods=None)
     value['rows'].append(row);existing.add(identity);added+=1;count+=1
  if count:per_section[label]=count
  elif assigned[section['id']] and not any(r['section']==label for r in value['rows']):missing.append(label)
 return value,{'added_planning_rows':added,'existing_rows_preserved':len(state['rows']),'daily_entries_preserved':len(state['entries']),'duplicate_concepts_skipped':duplicates,'allocation_sections':len(allocations),'rows_by_section':per_section,'assigned_sections_without_matching_syllabus':missing}
