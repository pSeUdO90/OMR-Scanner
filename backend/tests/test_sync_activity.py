import hashlib
import pytest
from fastapi import HTTPException
from app import academic_sync as sync,sync_activity as activity
from test_academic_sync import copies

def test_activity_is_owner_scoped_and_tracks_each_category(copies):
 with copies('local'):
  ref=hashlib.sha256(b'file').hexdigest()+'.png'
  op=activity.start(sync,1,[{'id':'results','direction':'push','records':3,'files':{ref:{'size':10}}},{'id':'exams','direction':'same','records':1,'files':{}}])['operation_id']
  activity.media(sync,1,op,ref,'push',5)
  view=activity.view(sync,1)['operations'][0]
  assert view['groups'][0]['bytes_done']==5 and view['groups'][0]['percent']<100
  assert view['groups'][1]['percent']==100
  assert activity.view(sync,2)['operations']==[]
  with pytest.raises(HTTPException):activity.phase(sync,2,op,'Completed',complete=True)
  activity.applied(sync,1,op,['results']);activity.phase(sync,1,op,'Completed',complete=True)
  assert all(g['percent']==100 for g in activity.view(sync,1)['operations'][0]['groups'])

def test_progress_reuse_counts_files_without_requiring_upload(copies):
 with copies('local'):
  ref=hashlib.sha256(b'file').hexdigest()+'.png'
  op=activity.start(sync,1,[{'id':'results','direction':'pull','records':1,'files':{ref:{'size':10}}}])['operation_id']
  activity.reuse(sync,1,op,[ref],'pull')
  group=activity.view(sync,1)['operations'][0]['groups'][0]
  assert group['files_done']==1 and group['bytes_done']==10
