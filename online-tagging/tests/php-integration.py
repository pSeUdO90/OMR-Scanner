"""Exercise the real PHP relay against the local Apps Script protocol mock."""
import httpx
url='http://127.0.0.1:5198/api.php'
headers={'Origin':'http://127.0.0.1:5198'}
client=httpx.Client(headers=headers)
assert client.get(url,params={'action':'bootstrap'}).status_code==401
assert client.post(url+'?action=login',json={'email':'qa@example.com','password':'wrong'},headers={'Origin':'http://evil.invalid'}).status_code==403
login=client.post(url+'?action=login',json={'email':'qa@example.com','password':'Disposable-QA-only-2026'})
assert login.status_code==200,login.text
assert 'HttpOnly' in login.headers.get('set-cookie','')
data=client.get(url+'?action=bootstrap').json();assert data['ok'],data
assert 'shared_secret' not in str(data) and 'password_hash' not in str(data)
client.headers['X-CSRF-Token']=data['csrf']
catalog=data['catalog'];context={'exam_id':16,'syllabus_id':1}
load=client.post(url+'?action=load',json=context).json();assert load['ok'],load
save={**context,'catalog_version':catalog['version'],'submission_id':'42345678-1234-1234-1234-123456789012','expected_revision':load['revision'],'questions':[{'question_no':1,'concept_ids':[12,13],'primary_concept_id':12,'difficulty':'medium','skill':'analytical','note':'Linked SI and dimensions'}]}
response=client.post(url+'?action=save',json=save);assert response.status_code==200,response.text
assert client.post(url+'?action=save',json=save).json()['duplicate']
save['questions'][0]['question_no']=4
assert client.post(url+'?action=save',json=save).status_code==403
save['questions'][0]['question_no']=1;save['questions'][0]['concept_ids']=[20];save['questions'][0]['primary_concept_id']=20
assert client.post(url+'?action=save',json=save).status_code==403
assert client.post(url+'?action=logout',json={}).status_code==200
assert client.get(url+'?action=bootstrap').status_code==401
print('PHP integration passed: session, CSRF/origin, catalog, save, retry, subject restrictions, logout.')
