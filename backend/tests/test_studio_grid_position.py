"""Use geometry and coordinate mappings exported by the real Studio helpers."""
from datetime import date
from pathlib import Path
import json
from uuid import uuid4

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest

from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import OmrLayout
from app.omr.processor import parse_layout


@pytest.mark.parametrize('profile',['keep-top','keep-bottom'])
def test_positioned_grid_save_reopen_print_import_and_evaluate(profile,tmp_path):
    snapshot=json.loads((Path(__file__).parent/'fixtures/grid_position'/f'{profile}.json').read_text())
    client=TestClient(app)
    client.put('/api/settings',json={'processed_images_dir':str(tmp_path/'processed')})
    name='Grid '+uuid4().hex[:8]
    group=client.post('/api/classes',json={'name':name})
    assert group.status_code==200,group.text
    assert client.post(f'/api/classes/{group.json()["id"]}/sections',json={'name':'A'}).status_code==200
    payload={'name':name,'total_questions':10,'options':'ABCD','config':snapshot['config'],
             'geometry':snapshot['geometry'],'blocks':snapshot['blocks'],'mapping':snapshot['mapping']}
    layouts=[];exam_id=None;student_id=None
    try:
        response=client.post('/api/layouts/studio',json=payload)
        assert response.status_code==200,response.text
        layout_id=response.json()['id'];layouts.append(layout_id)
        reopened=client.get(f'/api/layouts/{layout_id}').json()
        assert reopened['studio_geometry']==snapshot['geometry']
        with SessionLocal() as db:
            cfg=parse_layout(db.get(OmrLayout,layout_id).config_json)
        mapped=next(b for b in snapshot['mapping']['dataBlocks'] if b['blockType']=='GRID_MCQ')['targets']
        for option,target in zip(cfg['questions'][0]['options'],mapped[:4]):
            assert option['x']==pytest.approx(target['centerRelative']['xPct']/100)
            assert option['y']==pytest.approx(target['centerRelative']['yPct']/100)
        imported=client.post('/api/layouts/studio/import',files={'file':('mapping.json',json.dumps(snapshot['mapping']),'application/json')})
        assert imported.status_code==200,imported.text
        imported_id=imported.json()['id'];layouts.append(imported_id)
        imported_row=client.get(f'/api/layouts/{imported_id}').json()
        assert imported_row['studio_geometry']['gridOriginXMm']==snapshot['geometry']['gridOriginXMm']
        assert imported_row['studio_geometry']['gridOriginYMm']==snapshot['geometry']['gridOriginYMm']
        assert [(b['col0'],b['row0']) for b in imported_row['studio_blocks']]==[(b['col0'],b['row0']) for b in snapshot['blocks']]
        printed=client.get(f'/api/layouts/{layout_id}/blank-sheet.pdf')
        assert printed.status_code==200,printed.text
        doc=pdfium.PdfDocument(printed.content)
        try:
            assert len(doc)==1
            page=doc[0]
            try:
                assert page.get_size()==pytest.approx((210*72/25.4,297*72/25.4),abs=.02)
                bitmap=page.render(scale=200/72)
                try:image=cv2.cvtColor(np.array(bitmap.to_pil().convert('RGB')),cv2.COLOR_RGB2BGR)
                finally:bitmap.close()
            finally:page.close()
        finally:doc.close()
        g=snapshot['geometry'];scale=200/25.4;roll='00071234';key='ABCDABCDAB'
        for b in snapshot['blocks']:
            for r in range(b['rows']):
                for c in range(b['cols']):
                    fill=(b['blockType']=='GRID_DIGIT' and str(r)==roll[c])
                    fill|=(b['blockType']=='GRID_MCQ' and c>0 and 'ABCD'[c-1]==key[r])
                    if fill:
                        x=g['gridOriginXMm']+(b['col0']+c+.5)*g['cellWidthMm']
                        y=g['gridOriginYMm']+(b['row0']+r+.5)*g['cellHeightMm']
                        cv2.circle(image,(round(x*scale),round(y*scale)),round(g['bubbleDiameterMm']*.37*scale),(20,20,20),-1)
        image=cv2.copyMakeBorder(image,25,25,25,25,cv2.BORDER_CONSTANT,value=(255,255,255))
        h,w=image.shape[:2]
        image=cv2.warpAffine(image,cv2.getRotationMatrix2D((w/2,h/2),2,1),(w,h),borderValue=(255,255,255))
        student=client.post('/api/students',json={'roll_no':roll,'name':'Movable grid QA','class_name':name,'section':'A'})
        assert student.status_code==200,student.text
        student_id=student.json()['id']
        exam=client.post('/api/exams',json={'name':name,'exam_date':date.today().isoformat(),'exam_type':'Mock','layout_id':layout_id,'class_name':name,'section':'A'})
        assert exam.status_code==200,exam.text
        exam_id=exam.json()['id'];prefix=f'/api/exams/{exam_id}'
        assert client.put(prefix+'/answer-key',json={'key_string':key}).status_code==200
        ok,data=cv2.imencode('.jpg',image);assert ok
        uploaded=client.post(prefix+'/sheets',files=[('files',('moved-grid.jpg',data.tobytes(),'image/jpeg'))])
        assert uploaded.status_code==200 and uploaded.json()[0]['detected_roll']==roll,uploaded.text
        processed=client.post(prefix+'/process-omr')
        assert processed.status_code==200 and processed.json()['failed']==0,processed.text
        evaluated=client.post(prefix+'/evaluate')
        assert evaluated.status_code==200 and evaluated.json()=={'evaluated':1,'errors':[]},evaluated.text
        sheet=client.get(prefix+'/sheets').json()[0]
        assert (sheet['detected_roll'],sheet['student_id'],sheet['right_count'],sheet['raw_score'])==(roll,student_id,10,40)
    finally:
        if exam_id is not None:client.delete(f'/api/exams/{exam_id}')
        for layout_id in layouts:client.delete(f'/api/layouts/{layout_id}')
        if student_id is not None:client.delete(f'/api/students/{student_id}')


@pytest.mark.parametrize('value',[True,None,'12',-1])
def test_api_rejects_invalid_explicit_grid_origins(value):
    snapshot=json.loads((Path(__file__).parent/'fixtures/grid_position/keep-top.json').read_text())
    snapshot['geometry']['gridOriginXMm']=value
    response=TestClient(app).post('/api/layouts/studio',json={
        'name':uuid4().hex,'total_questions':10,'options':'ABCD','config':snapshot['config'],
        'geometry':snapshot['geometry'],'blocks':snapshot['blocks'],
    })
    assert response.status_code==400,response.text
