"""Minimal private identity comparison; never imports or changes student rows."""
from datetime import datetime,timezone

def compare_students(source,destination,groups):
 sending={row['id']:row['roll_no'] for row in source}
 receiving={row['id']:row['roll_no'] for row in destination}
 shared=set(sending)&set(receiving)
 conflicts=[{'id':key,'office_roll':sending[key],'website_roll':receiving[key]} for key in sorted(shared) if sending[key]!=receiving[key]]
 office_only=[{'id':key,'roll':sending[key]} for key in sorted(set(sending)-set(receiving))]
 website_only=[{'id':key,'roll':receiving[key]} for key in sorted(set(receiving)-set(sending))]
 return {'received_utc':datetime.now(timezone.utc).isoformat(),'sending_groups':groups,
         'office_students':len(sending),'website_students':len(receiving),
         'same_id_different_roll_count':len(conflicts),'same_id_different_roll':conflicts[:50],
         'office_only_count':len(office_only),'office_only':office_only[:50],
         'website_only_count':len(website_only),'website_only':website_only[:50]}

def record_comparison(sync,documents,expected=None):
 for document in documents:sync.validate_document(document)
 if len(documents)==1 and documents[0]['group']=='exams':
  # Private metadata-only capture enables isolated dry-run replay of the real
  # failing catalog. This category contains no account password rows.
  sync.write_private('last-exam-preflight.json',{'documents':documents,'expected':expected or {}})
 rows=next((doc['tables']['students'] for doc in documents if 'students' in doc['tables']),None)
 if rows is None:rows=next((doc['identities']['students'] for doc in documents if 'students' in doc['identities']),None)
 if rows is None:return None
 with sync.connect_db() as db:destination=[dict(row) for row in db.execute('SELECT id,roll_no FROM students')]
 report=compare_students(rows,destination,[doc['group'] for doc in documents]);report['server_preflight']='validating'
 report['table_counts']={name:len(values) for doc in documents for name,values in doc['tables'].items()}
 report['incoming_student_references']=[{'table':name,'id':row.get('student_id'),'roster_roll':row.get('roll_no')} for doc in documents for name,values in doc['tables'].items() for row in values if row.get('student_id') is not None][:100]
 sync.write_private('student-comparison.json',report)
 return report
