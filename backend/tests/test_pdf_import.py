import copy
import csv
from io import BytesIO, StringIO
from datetime import date
import json
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from openpyxl import load_workbook

from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import Exam, OmrLayout
from app.omr.pdf_layout import config_from_pdf_project, generate_pdf_layout_sheet
from app.omr.processor import evaluate_image, parse_layout


def project():
    data = json.loads((Path(__file__).parent/'fixtures/pdf_project.json').read_text(encoding='utf8'))
    data['title'] = 'PDF import '+uuid4().hex[:10]
    return data


def test_measured_geometry_and_printed_digit_order_are_not_reflowed():
    p = project();cfg = config_from_pdf_project(p)
    b = next(b for b in p['blocks'] if b['kind']=='mcq')
    q1,q16 = cfg['questions'][0],cfg['questions'][15]
    assert q1['options'][0]['x'] == b['x']/p['page']['width']
    assert q16['options'][0]['y'] == (b['y']+b['rowOffsets'][15])/p['page']['height']
    assert q1['options'][0]['rx'] != q1['options'][0]['ry']
    first = [b['digit'] for b in cfg['roll']['bubbles'] if b['col']==0]
    assert first == list('1234567890')
    assert len(cfg['questions']) == 180


def test_filled_pdf_layout_aligns_and_reads_all_180_answers_and_eight_roll_digits():
    cfg = config_from_pdf_project(project())
    answers={q:'ABCD'[(q-1)%4] for q in range(1,181)}
    image = generate_pdf_layout_sheet(cfg, '80000001', answers)
    for angle in (0,2,-2):
        h,w=image.shape[:2]
        matrix=cv2.getRotationMatrix2D((w/2,h/2),angle,1)
        scanned=cv2.warpAffine(image,matrix,(w,h),borderValue=(255,255,255))
        result=evaluate_image(scanned,cfg)
        assert result['roll']=='80000001',angle
        assert result['answers']=={str(k):v for k,v in answers.items()},angle


def test_reconstructed_text_stays_inside_its_measured_pdf_width():
    p=project()
    p['texts']=[{'id':'fitted','text':'WWWWWWWW','x':75,'y':65,'width':10,'size':4,'bold':False}]
    p['rules']=[]
    image=generate_pdf_layout_sheet(config_from_pdf_project(p))
    scale=200/25.4
    crop=image[round(55*scale):round(66*scale),round(70*scale):round(110*scale)]
    ys,xs=np.where(cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)<100)
    assert len(xs)>20
    left=xs.min()/scale+70;right=xs.max()/scale+70
    assert 74.8 <= left <= 76
    assert 84 <= right <= 85.2


@pytest.mark.parametrize('change', ['overlap','questions','markers','digits','boolean','external-image','bad-page','bad-source','bad-text','bad-rule','frame-collision'])
def test_server_rejects_unsafe_or_ambiguous_imports(change):
    p=project()
    b=next(b for b in p['blocks'] if b['kind']=='mcq')
    if change=='overlap': b['bubbleWidth']=b['pitchX']+1
    elif change=='questions': next(x for x in p['blocks'] if x['kind']=='mcq' and x['firstQuestion']==46)['firstQuestion']=1
    elif change=='markers': p['marks']=[]
    elif change=='digits': next(x for x in p['blocks'] if x['kind']=='digit')['rowLabels']=['0']*10
    elif change=='boolean': b['rows']=True
    elif change=='external-image': p['background']='https://example.invalid/image.png'
    elif change=='bad-page': p['page']=['wrong']
    elif change=='bad-source': p['source']=['wrong']
    elif change=='bad-text': p['texts']=['wrong']
    elif change=='bad-rule': p['rules']=['wrong']
    elif change=='frame-collision':
        p['rules'].append({'id':'bad-frame','x1':b['x']+b['bubbleWidth']/2,'x2':b['x']+b['bubbleWidth']/2,'y1':b['y']-5,'y2':b['y']+5,'stroke':.2})
    with pytest.raises(ValueError): config_from_pdf_project(p)


def test_api_save_reopen_print_evaluate_and_protect_layout_used_by_exam():
    client=TestClient(app);p=project()
    response=client.post('/api/layouts/pdf',json={'project':p})
    assert response.status_code==200,response.text
    row=response.json();layout_id=row['id']
    assert row['is_pdf_import'] is True and row['total_questions']==180
    legacy=client.put(f'/api/layouts/{layout_id}',data={'name':p['title'],'total_questions':180})
    assert legacy.status_code==400
    assert client.post(f'/api/layouts/{layout_id}/blocks',json={'blocks':[]}).status_code==400
    reopened=client.get(f'/api/layouts/{layout_id}/pdf-project').json()
    assert reopened['project']['blocks'][1]['rowOffsets']==p['blocks'][1]['rowOffsets']
    p['title']+=' edited'
    assert client.put(f'/api/layouts/{layout_id}/pdf',json={'project':p}).status_code==200
    pdf=client.get(f'/api/layouts/{layout_id}/blank-sheet.pdf')
    assert pdf.status_code==200 and pdf.content.startswith(b'%PDF')
    document=pdfium.PdfDocument(pdf.content)
    assert len(document)==1
    assert document[0].get_size()==pytest.approx((210*72/25.4,297*72/25.4),abs=.02)
    roll='8'+uuid4().hex[:7].translate(str.maketrans('abcdef','123456'))
    student=client.post('/api/students',json={'roll_no':roll,'name':'PDF workflow test'})
    assert student.status_code==200,student.text
    exam=client.post('/api/exams',json={'name':'PDF workflow','exam_date':date.today().isoformat(),'exam_type':'Mock','layout_id':layout_id})
    assert exam.status_code==200,exam.text
    prefix=f"/api/exams/{exam.json()['id']}"
    assert client.put(prefix+'/answer-key',json={'key_string':'A'*180}).status_code==200
    cfg=config_from_pdf_project(p)
    image=generate_pdf_layout_sheet(cfg,roll,{q:'A' for q in range(1,181)})
    ok,encoded=cv2.imencode('.png',image);assert ok
    uploaded=client.post(prefix+'/sheets',files=[('files',('filled.png',encoded.tobytes(),'image/png'))])
    assert uploaded.status_code==200,uploaded.text
    evaluated=client.post(prefix+'/evaluate')
    assert evaluated.json()['evaluated']==1,evaluated.text
    sheets=client.get(prefix+'/sheets').json()
    assert sheets[0]['right_count']==180 and sheets[0]['raw_score']==720,sheets
    assert sheets[0]['student_id']==student.json()['id']
    exported=client.get(prefix+'/results.csv')
    assert exported.status_code==200 and roll in exported.text
    rows=list(csv.DictReader(StringIO(exported.content.decode('utf-8-sig'))))
    assert any(roll in row.values() and '720.0' in row.values() for row in rows)
    workbook=client.get(prefix+'/results.xlsx')
    assert workbook.status_code==200
    cells=list(load_workbook(BytesIO(workbook.content),read_only=True).active.values)
    assert any(roll in row and 720 in row for row in cells)
    with SessionLocal() as db:
        original=db.get(OmrLayout,layout_id).config_json
    locked=client.put(f'/api/layouts/{layout_id}/pdf',json={'project':p})
    assert locked.status_code==409
    copied=client.post('/api/layouts/pdf',json={'project':p})
    assert copied.status_code==200 and copied.json()['id']!=layout_id
    with SessionLocal() as db:
        assert db.get(OmrLayout,layout_id).config_json==original
    client.delete(prefix)
    client.delete(f'/api/layouts/{copied.json()["id"]}')
    client.delete(f'/api/layouts/{layout_id}')
    client.delete(f'/api/students/{student.json()["id"]}')


def test_new_endpoints_require_authentication():
    from fastapi.testclient import TestClient as RawClient
    response=RawClient(app).post('/api/layouts/pdf',json={'project':project()})
    assert response.status_code==401
