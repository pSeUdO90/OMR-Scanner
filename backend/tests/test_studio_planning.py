import sqlite3
from app.studio_planning import populate

def fixture():
 db=sqlite3.connect(':memory:');db.executescript("CREATE TABLE subjects(id INTEGER,name TEXT);CREATE TABLE academic_classes(id INTEGER,name TEXT);CREATE TABLE academic_sections(id INTEGER,class_id INTEGER,name TEXT);CREATE TABLE app_users(id INTEGER,is_active INTEGER,role TEXT);CREATE TABLE teachers(id INTEGER,subject_id INTEGER,user_id INTEGER,is_active INTEGER);CREATE TABLE teacher_assignments(teacher_id INTEGER,class_id INTEGER,section_id INTEGER);CREATE TABLE syllabus_nodes(id INTEGER,curriculum_id INTEGER,subject_id INTEGER,parent_id INTEGER,level TEXT,name TEXT,class_name TEXT);INSERT INTO subjects VALUES(1,'Physics');INSERT INTO academic_classes VALUES(1,'11'),(2,'9'),(3,'DROPPER');INSERT INTO academic_sections VALUES(1,1,'A'),(2,2,'A'),(3,3,'A');INSERT INTO app_users VALUES(1,1,'teacher');INSERT INTO teachers VALUES(1,1,1,1);INSERT INTO teacher_assignments VALUES(1,1,NULL),(1,2,NULL),(1,3,NULL);INSERT INTO syllabus_nodes VALUES(1,1,1,NULL,'chapter','Chapter','11'),(2,1,1,1,'topic','Topic','11'),(3,1,1,2,'subtopic','Concept','11'),(4,2,1,NULL,'chapter','Chapter','11'),(5,2,1,4,'topic','Topic','11'),(6,2,1,5,'subtopic','Concept','11');")
 return db

def test_populates_pending_only_for_allotted_subject_and_matching_class():
 db=fixture();original={'rows':[],'entries':[{'id':'old-entry'}],'master':{'allocations':{}}};state,report=populate(db,original)
 assert len(state['rows'])==2 and all(r['status']=='Pending' for r in state['rows'])
 assert {r['section'] for r in state['rows']}=={'11-A','DROPPER-A'}
 assert state['entries']==original['entries'] and original['rows']==[]
 assert report['assigned_sections_without_matching_syllabus']==['9-A']
 assert state['master']['allocations']['11-A'][0]['teacherIds']==[1]
 assert db.execute('SELECT COUNT(*) FROM teacher_assignments').fetchone()[0]==3
 db.close()

def test_repeated_import_deduplicates_and_keeps_existing_status():
 db=fixture();state,_=populate(db,{'rows':[],'entries':[],'master':{}});state['rows'][0]['status']='Completed';again,report=populate(db,state)
 assert len(again['rows'])==2 and again['rows'][0]['status']=='Completed' and report['added_planning_rows']==0
 db.close()
