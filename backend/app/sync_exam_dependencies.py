"""Only referenced parent identities belong to an exam-catalog transaction.

Student IDs are never rewritten or matched by stripping roll-number zeroes.
Other sync categories retain their conservative whole-category checks.
"""
import json
from collections import defaultdict
from .database import Base
from .academic import key

def scope_exam_dependencies(document,incoming,db,fail):
 if document['group']!='exams':return None
 required=defaultdict(set)
 def need(table,value):
  if value is not None and table not in incoming:required[table].add((value,))
 for name,rows in document['tables'].items():
  table=Base.metadata.tables[name]
  for column in table.columns:
   for fk in column.foreign_keys:
    parent=fk.column.table.name
    if parent in document['identities']:
     for row in rows:need(parent,row[column.name])
 def decoded(value,default):
  if value is None or value=='':return default
  if isinstance(value,str):
   try:return json.loads(value)
   except (ValueError,TypeError):fail('An exam contains invalid JSON settings.',400)
  return value
 scopes=[]
 for row in document['tables'].get('exams',[]):
  teacher_ids=decoded(row.get('teacher_ids'),[])
  if not isinstance(teacher_ids,list):fail('An exam contains invalid teacher references.',400)
  for teacher in teacher_ids:need('teachers',teacher)
  scopes.append(row)
 for row in document['tables'].get('exam_templates',[]):
  config=decoded(row.get('config_json'),{})
  if not isinstance(config,dict):fail('An exam template contains invalid settings.',400)
  scopes.append(config);need('syllabus_curricula',config.get('syllabus_id'))
  for item in config.get('subject_maps',[]):need('subjects',item.get('subject_id'))
  layout=config.get('layout_id')
  layouts={r['id'] for r in incoming.get('omr_layouts',[])}
  if layout is not None and layout not in layouts and not db.execute('SELECT 1 FROM omr_layouts WHERE id=?',(layout,)).fetchone():fail('An exam template references a missing layout. Include its layout in the same sync.')
 # Teacher identity uses its linked login; validate that login as well.
 teacher_proofs={r['id']:r for r in document['identities'].get('teachers',[])}
 for teacher_id, in required.get('teachers',set()):
  proof=teacher_proofs.get(teacher_id)
  if proof:need('app_users',proof.get('user_id'))
 # Exam class/section values are labels, not numeric registry IDs.
 classes=incoming.get('academic_classes')
 if classes is None:classes=[dict(r) for r in db.execute('SELECT id,name FROM academic_classes')]
 sections=incoming.get('academic_sections')
 if sections is None:sections=[dict(r) for r in db.execute('SELECT class_id,name FROM academic_sections')]
 class_ids={key(r['name']):r['id'] for r in classes}
 for scope in scopes:
  names=decoded(scope.get('class_names'),None)
  if names is None:names=[scope['class_name']] if scope.get('class_name') else []
  if not isinstance(names,list):fail('An exam contains invalid class references.',400)
  if any(key(name) not in class_ids for name in names):fail('An incoming exam uses a class missing from the receiving Academic masters. Include that master data in the sync.')
  wanted={class_ids[key(name)] for name in names}
  allowed={key(r['name']) for r in sections if not wanted or r['class_id'] is None or r['class_id'] in wanted}
  if any(key(name) not in allowed for name in str(scope.get('section') or '').split(',') if name.strip()):fail('An incoming exam uses a section missing from the receiving Academic masters. Include that master data in the sync.')
 return required
