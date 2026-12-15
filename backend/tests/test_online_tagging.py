import base64,hashlib,hmac,json
import pytest
from fastapi.testclient import TestClient as RawClient
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app import online_tagging as service

def test_catalog_contains_no_students_marks_accounts_or_keys():
    client=TestClient(app)
    from test_exam_syllabus_selection import make_layout
    layout=make_layout(client)
    subject=client.post('/api/subjects',json={'name':'Online export physics','code':'OEP'}).json()
    syllabus=client.post('/api/syllabus/curricula',json={'name':'Online export syllabus','version':'2026'}).json()
    chapter=client.post(f'/api/syllabus/curricula/{syllabus["id"]}/nodes',json={'name':'Measurements','subject_id':subject['id']}).json()
    topic=client.post(f'/api/syllabus/curricula/{syllabus["id"]}/nodes',json={'name':'SI units','subject_id':subject['id'],'parent_id':chapter['id']}).json()
    response=client.post('/api/exams',json={'name':'Export exam','exam_date':'2026-12-14','layout_id':layout['id'],'syllabus_id':syllabus['id'],'subject_maps':[{'subject_id':subject['id'],'start_q':1,'end_q':2}],'answer_key':{'1':'A'}})
    assert response.status_code==200,response.text
    with SessionLocal() as db:catalog=service.build_catalog(db)
    exported=next(e for e in catalog['exams'] if e['id']==response.json()['id'])
    assert exported['name']=='Export exam' and exported['syllabus_id']==syllabus['id']
    nodes=next(c for c in catalog['syllabi'] if c['id']==syllabus['id'])['nodes']
    assert next(n for n in nodes if n['id']==topic['id'])['parent_id']==chapter['id']
    assert set(catalog)=={'schema','subjects','syllabi','exams'}
    for exam in catalog['exams']:
        assert set(exam)=={'id','name','exam_date','status','total_questions','syllabus_id','subject_maps','assigned_teacher_emails'}
    for syllabus in catalog['syllabi']:
        assert 'nodes' in syllabus
        for node in syllabus['nodes']:assert 'parent_id' in node and 'path' in node

def test_publishing_secret_stays_private_and_blank_keeps_saved_value(tmp_path,monkeypatch):
    monkeypatch.setattr(service,'CONFIG_PATH',tmp_path/'private/config.json')
    client=TestClient(app);url='https://omr.jeeneetprep.in/publish.php';secret='p'*64
    saved=client.put('/api/online-tagging/config',json={'url':url,'publish_secret':secret})
    assert saved.status_code==200,saved.text
    read=client.get('/api/online-tagging/config');assert read.json()['configured'] and secret not in read.text
    assert client.put('/api/online-tagging/config',json={'url':url,'publish_secret':''}).status_code==200
    assert service.read_config()['publish_secret']==secret
    assert client.put('/api/online-tagging/config',json={'url':'http://evil.example/','publish_secret':secret}).status_code==400
    assert RawClient(app).post('/api/online-tagging/push',json={}).status_code==401


def test_test_site_has_separate_settings_secret_and_endpoint(tmp_path,monkeypatch):
    import httpx
    monkeypatch.setattr(service,'CONFIG_PATH',tmp_path/'private/config.json')
    client=TestClient(app)
    endpoint='/api/online-tagging'
    prod={'url':service.publish_url('production'),'publish_secret':'p'*64,'auto_pull':True}
    test={'url':service.publish_url('test'),'publish_secret':'t'*64,'auto_pull':True}
    assert client.put(endpoint+'/config',json=prod).status_code==200
    assert client.put(endpoint+'/config',json=test).status_code==400
    assert client.put(endpoint+'/test/config',json=prod).status_code==400
    assert client.put(endpoint+'/test/config',json={**test,'publish_secret':''}).status_code==400
    assert client.put(endpoint+'/test/config',json={**test,'publish_secret':prod['publish_secret']}).status_code==400
    assert client.put(endpoint+'/test/config',json=test).status_code==200
    assert client.put(endpoint+'/test/config',json={**test,'publish_secret':''}).status_code==200
    assert service.read_config()==prod
    assert service.read_config('test')=={**test,'auto_pull':False}
    for path in ('/config','/test/config'):
        read=client.get(endpoint+path)
        assert read.json()['configured'] and all(secret not in read.text for secret in ('p'*64,'t'*64))

    sent=[]
    class Remote:
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,json):
            sent.append((url,json))
            return httpx.Response(200,json={'ok':True,'components':['exams'],'version':'online','exams':1},
                                  request=httpx.Request('POST',url))
    monkeypatch.setattr(service.httpx,'Client',Remote)
    assert client.post(endpoint+'/test/sync',json={'components':['exams']}).status_code==200
    assert client.post(endpoint+'/sync',json={'components':['exams']}).status_code==200
    assert [url for url,_ in sent]==[test['url'],prod['url']]
    for (_,envelope),settings in zip(sent,[test,prod]):
        assert envelope['signature']==hmac.new(settings['publish_secret'].encode(),
            f"{envelope['timestamp']}.{envelope['payload']}".encode(),hashlib.sha256).hexdigest()

def test_signature_matches_relay_protocol():
    body=service.sign({'action':'publish_catalog','catalog':{'name':'Unicode Physics Î”'}},'s'*64,timestamp=123)
    assert json.loads(base64.b64decode(body['payload']))['catalog']['name']=='Unicode Physics Î”'
    assert body['signature']==hmac.new(('s'*64).encode(),('123.'+body['payload']).encode(),hashlib.sha256).hexdigest()

def test_unconfigured_push_fails_without_touching_database(tmp_path,monkeypatch):
    monkeypatch.setattr(service,'CONFIG_PATH',tmp_path/'missing.json')
    client=TestClient(app);response=client.post('/api/online-tagging/push',json={})
    assert response.status_code==400 and 'Configure' in response.text


def test_push_signs_the_catalog_and_does_not_follow_foreign_redirect(tmp_path,monkeypatch):
    import httpx
    monkeypatch.setattr(service,'CONFIG_PATH',tmp_path/'private/config.json')
    service.save_config('https://omr.jeeneetprep.in/publish.php','p'*64)
    sent=[]
    class Remote:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,json):
            sent.append(json)
            return httpx.Response(302,headers={'location':'https://evil.invalid/collect'},request=httpx.Request('POST',url))
        def get(self,url):raise AssertionError('Foreign redirect must not be requested')
    monkeypatch.setattr(service.httpx,'Client',Remote)
    with SessionLocal() as db:
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as error:service.push_catalog(db)
        assert error.value.status_code==502
    payload=json.loads(base64.b64decode(sent[0]['payload']))
    assert payload['action']=='publish_components'
    assert payload['components']==['exams','syllabus','teachers']
    assert set(payload['catalog'])=={'schema','subjects','exams','syllabi'}


@pytest.mark.parametrize(('selected','catalog_fields','response_fields'),[
    ('exams',{'schema','subjects','exams'},{'exams'}),
    ('syllabus',{'schema','subjects','syllabi'},{'syllabi','concepts'}),
    ('teachers',set(),{'teachers'}),
])
def test_push_sends_and_reports_only_selected_component(monkeypatch,selected,catalog_fields,response_fields):
    import httpx
    monkeypatch.setattr(service,'read_config',lambda:{'url':'https://omr.jeeneetprep.in/publish.php','publish_secret':'p'*64})
    if selected!='teachers':
        def unexpected_accounts(_db):
            pytest.fail('A metadata-only sync must not read teacher credentials')
        monkeypatch.setattr(service,'build_teacher_accounts',unexpected_accounts)

    class Remote:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,**kwargs):
            payload=json.loads(base64.b64decode(kwargs['json']['payload']))
            assert payload['components']==[selected]
            assert set(payload.get('catalog',{}))==catalog_fields
            assert ('teacher_sync' in payload)==(selected=='teachers')
            count=len(payload.get('teacher_sync',{}).get('accounts',[]))
            return httpx.Response(200,json={'ok':True,'components':[selected],'version':'online',
                'exams':1,'syllabi':1,'concepts':5,'teachers':count,'teacher_sync':'gv-omr-teachers-v1'},
                request=httpx.Request('POST',url))
    monkeypatch.setattr(service.httpx,'Client',Remote)
    response=TestClient(app).post('/api/online-tagging/sync',json={'components':[selected]})
    assert response.status_code==200,response.text
    assert set(response.json())=={'components','version'}|response_fields


@pytest.mark.parametrize(('components','status'),[([],422),(['unknown'],422),(['exams','exams'],400)])
def test_invalid_sync_selections_do_not_publish(components,status):
    assert TestClient(app).post('/api/online-tagging/sync',json={'components':components}).status_code==status
