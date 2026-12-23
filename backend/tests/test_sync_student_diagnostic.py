from app.sync_student_diagnostic import compare_students

def test_student_comparison_distinguishes_missing_rows_and_conflicting_ids():
 source=[{'id':1,'roll_no':'001'},{'id':2,'roll_no':'002'},{'id':4,'roll_no':'004'}]
 destination=[{'id':1,'roll_no':'001'},{'id':2,'roll_no':'099'},{'id':3,'roll_no':'003'}]
 report=compare_students(source,destination,['masters','exams'])
 assert report['same_id_different_roll']==[{'id':2,'office_roll':'002','website_roll':'099'}]
 assert report['office_only']==[{'id':4,'roll':'004'}]
 assert report['website_only']==[{'id':3,'roll':'003'}]
 assert source[1]['roll_no']=='002' and destination[1]['roll_no']=='099'

def test_student_comparison_keeps_leading_zeroes_and_omits_names():
 report=compare_students([{'id':1,'roll_no':'0001','name':'Private name'}],[{'id':1,'roll_no':'0001'}],['exams'])
 assert report['same_id_different_roll_count']==0 and report['office_only_count']==0
 assert 'Private name' not in str(report)
