"""Evaluate independently marked, rendered print PDFs, never a live database."""
import csv
from contextlib import closing
from datetime import date
from io import BytesIO,StringIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

import cv2
import numpy as np
from openpyxl import load_workbook
from PIL import Image
import pypdfium2 as pdfium
import pytest

from conftest import TestClient
from app.main import app
from app.database import DATA_DIR,UPLOAD_DIR,SessionLocal
from app.models import OmrLayout
from app.omr.processor import evaluate_image,parse_layout

FIXTURES=Path(__file__).parent/'fixtures/custom_pdf'
PROFILES=['large-oval','wide-oval','close-round']

@pytest.fixture(scope='module',autouse=True)
def clean_up_disposable_records():
    from app.models import Exam,Student
    models=[Exam,OmrLayout,Student]
    with SessionLocal() as db:
        initial={model:{row[0] for row in db.query(model.id).all()} for model in models}
        # Earlier legacy fixtures can leave exam references to deleted layouts.
        # SQLite may reuse those IDs. Keep this module's new layouts above every
        # existing reference rather than weakening the application's geometry lock.
        from sqlalchemy import func
        ceiling=max(db.query(func.max(Exam.layout_id)).scalar() or 0,db.query(func.max(OmrLayout.id)).scalar() or 0)
        template=db.query(OmrLayout).first()
        db.add(OmrLayout(id=ceiling+1,slug='qa-reserve-'+uuid4().hex,name='QA ID reservation '+uuid4().hex,
            description='',total_questions=template.total_questions if template else 1,options=template.options if template else 'ABCD',
            config_json=template.config_json if template else '{}',is_builtin=False,is_finalized=False))
        db.commit()
    yield
    client=TestClient(app)
    for model,route in zip(models,['exams','layouts','students']):
        with SessionLocal() as db:
            created={row[0] for row in db.query(model.id).all()}-initial[model]
        for row_id in created:
            response=client.delete(f'/api/{route}/{row_id}')
            assert response.status_code==200,response.text

def project(name):
    p=json.loads((FIXTURES/f'{name}.json').read_text(encoding='utf8'))
    p['title']+=' '+uuid4().hex[:8]
    return p

def rendered(blob,dpi=200):
    doc=pdfium.PdfDocument(blob)
    page=doc[0]
    image=cv2.cvtColor(np.array(page.render(scale=dpi/72).to_pil().convert('RGB')),cv2.COLOR_RGB2BGR)
    size=page.get_size()
    page.close();doc.close()
    return image,size

def marked_print(blob,p,roll,answers,*,dpi=200,angle=0,bed=0):
    image,_=rendered(blob,dpi)
    # Mark physical positions from the editable document, independently of
    # the backend's converted evaluation coordinates and sample generator.
    scale=dpi/25.4
    for b in p['blocks']:
        if not b['enabled']:continue
        for row in range(b['rows']):
            for col in range(b['cols']):
                fill=(b['kind']=='mcq' and b['options'][col] in answers.get(b['firstQuestion']+row,''))
                fill|=(b['kind']=='digit' and 'roll' in b['binding'].lower() and roll[col]==b['rowLabels'][row])
                if fill:
                    x=(b['x']+b['colOffsets'][col])*scale;y=(b['y']+b['rowOffsets'][row])*scale
                    cv2.ellipse(image,(round(x),round(y)),(round(b['bubbleWidth']*.38*scale),round(b['bubbleHeight']*.38*scale)),0,0,360,(35,35,35),-1)
    if bed:image=cv2.copyMakeBorder(image,bed,bed,bed,bed,cv2.BORDER_CONSTANT,value=(255,255,255))
    h,w=image.shape[:2]
    image=cv2.warpAffine(image,cv2.getRotationMatrix2D((w/2,h/2),angle,1),(w,h),borderValue=(255,255,255))
    return cv2.GaussianBlur(image,(3,3),.45)

def setup(client,p,name):
    registered=client.post('/api/classes',json={'name':name})
    assert registered.status_code==200,registered.text
    assert client.post(f'/api/classes/{registered.json()["id"]}/sections',json={'name':'A'}).status_code==200
    initial=json.loads((FIXTURES.parent/'pdf_project.json').read_text(encoding='utf8'))
    initial['title']=p['title']
    response=client.post('/api/layouts/pdf',json={'project':initial})
    assert response.status_code==200,response.text
    layout_id=response.json()['id']
    with SessionLocal() as db:
        from app.models import Exam
        layout=db.get(OmrLayout,layout_id)
        reference_state={'id':layout_id,'builtin':layout.is_builtin,'exams':[(x.id,x.name,x.layout_id) for x in db.query(Exam).filter(Exam.layout_id==layout_id)]}
    update=client.put(f'/api/layouts/{layout_id}/pdf',json={'project':p})
    assert update.status_code==200,(update.text,reference_state)
    reopened=client.get(f'/api/layouts/{layout_id}/pdf-project').json()['project']
    assert reopened['blocks']==p['blocks']
    exam=client.post_exam(json={'name':name,'exam_date':date.today().isoformat(),'exam_type':'Mock','layout_id':layout_id,'class_name':name,'section':'A','batch':'QA'})
    assert exam.status_code==200,exam.text
    return layout_id,exam.json()['id']

def artifact(name,content):
    directory=os.environ.get('OMR_WORKFLOW_ARTIFACT_DIR')
    if directory:
        path=Path(directory)/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)

@pytest.mark.parametrize('profile',PROFILES)
def test_custom_pdf_save_print_scan_score_publish_and_exports(profile,tmp_path):
    client=TestClient(app);p=project(profile);name='QA '+profile
    client.put('/api/settings',json={'processed_images_dir':str(tmp_path/'processed')})
    layout_id,exam_id=setup(client,p,name);prefix=f'/api/exams/{exam_id}'
    p['title']+=' saved'
    # Exam-used geometry is protected after the editable save/update round trip.
    assert client.put(f'/api/layouts/{layout_id}/pdf',json={'project':p}).status_code==409
    blank=client.get(f'/api/layouts/{layout_id}/blank-sheet.pdf')
    assert blank.status_code==200,blank.text
    _,size=rendered(blank.content)
    assert size==pytest.approx((210*72/25.4,297*72/25.4),abs=.02)
    key={q:'ABCD'[(q-1)%4] for q in range(1,181)}
    assert client.put(prefix+'/answer-key',json={'key_string':'ABCD'*45}).status_code==200
    mixed=dict(key)
    for q in range(1,11):mixed[q]='ABCD'[('ABCD'.index(key[q])+1)%4]
    for q in range(11,16):mixed[q]=''
    for q in range(16,21):mixed[q]='AB'
    cases=[('all-correct',key,200,0,(180,0,0,0,720)),('mixed',mixed,150,2,(160,10,5,5,625)),('blank',{},300,-2,(0,0,180,0,0))]
    case_number=PROFILES.index(profile)+1
    expected={};files=[]
    for index,(label,answers,dpi,angle,score) in enumerate(cases):
        roll=f'0{case_number:02d}0000{index}'
        student=client.post('/api/students',json={'roll_no':roll,'name':label,'class_name':name,'section':'A','session':'QA'})
        assert student.status_code==200,student.text
        expected[roll]=score
        # Exercise both application Print PDF and browser vector-PDF export.
        source=blank.content if index!=1 else (FIXTURES/f'{profile}.pdf').read_bytes()
        scan=marked_print(source,p,roll,answers,dpi=dpi,angle=angle,bed=round(dpi*.18))
        ok,encoded=cv2.imencode('.jpg' if index==0 else '.png',scan);assert ok
        data=encoded.tobytes();suffix='jpg' if index==0 else 'png';mime='image/jpeg' if index==0 else 'image/png'
        if index==1:
            buf=BytesIO();Image.fromarray(cv2.cvtColor(scan,cv2.COLOR_BGR2RGB)).save(buf,format='PDF',resolution=dpi)
            data=buf.getvalue();suffix='pdf';mime='application/pdf'
        files.append(('files',(label+'.'+suffix,data,mime)))
        artifact(f'{profile}/{label}-scan.{suffix}',data)
    uploaded=client.post(prefix+'/sheets',files=files)
    assert uploaded.status_code==200,uploaded.text
    processed=client.post(prefix+'/process-omr')
    assert processed.status_code==200 and processed.json()['failed']==0,processed.text
    evaluated=client.post(prefix+'/evaluate')
    assert evaluated.status_code==200 and evaluated.json()=={'evaluated':3,'errors':[]},evaluated.text
    results=client.get(prefix+'/results').json()
    assert results['appeared']==3 and results['excluded_sheets']==0,results
    for row in results['results']:
        assert (row['right'],row['wrong'],row['left'],row['invalid'],row['score'])==expected[row['roll_no']],row
        assert row['max_score']==720
    assert client.post(prefix+'/publish').status_code==200
    csv_response=client.get(prefix+'/results.csv');xlsx=client.get(prefix+'/results.xlsx')
    assert csv_response.status_code==xlsx.status_code==200
    csv_rows=list(csv.DictReader(StringIO(csv_response.content.decode('utf-8-sig'))))
    workbook=load_workbook(BytesIO(xlsx.content),data_only=True)
    rows=list(workbook['Rank list'].values)
    for row,excel in zip(csv_rows,rows[1:]):
        assert row['Roll No'].startswith('0') and excel[1]==row['Roll No']
        assert float(row['Score'])==expected[row['Roll No']][-1]==excel[9]
        assert tuple(int(row[k]) for k in ['Right','Wrong','Left','Invalid'])==expected[row['Roll No']][:-1]
    assert len(list(workbook['Item analysis'].values))==181
    artifact(f'{profile}/blank-print.pdf',blank.content)
    artifact(f'{profile}/browser-vector-print.pdf',(FIXTURES/f'{profile}.pdf').read_bytes())
    artifact(f'{profile}/results.csv',csv_response.content);artifact(f'{profile}/results.xlsx',xlsx.content)
    artifact(f'{profile}/results.json',json.dumps(results,indent=2).encode())

def test_custom_pdf_sample_and_prefilled_print_keep_shape_alignment_and_paper_size(tmp_path):
    client=TestClient(app);p=project('wide-oval');name='QA sample '+uuid4().hex[:8]
    layout_id,exam_id=setup(client,p,name);prefix=f'/api/exams/{exam_id}'
    rolls=['00070001','00070002']
    for roll in rolls:
        assert client.post('/api/students',json={'roll_no':roll,'name':'QA student '+roll,'class_name':name,'section':'A','session':'QA'}).status_code==200
    assert client.put(prefix+'/answer-key',json={'key_string':'ABCD'*45}).status_code==200
    response=client.post(prefix+'/sample-sheet',data={'roll':rolls[0]})
    assert response.status_code==200,response.text
    assert client.post(prefix+'/evaluate').json()=={'evaluated':1,'errors':[]}
    sample=client.get(prefix+'/sheets').json()[0]
    assert (sample['detected_roll'],sample['right_count'],sample['raw_score'])==(rolls[0],180,720),sample
    with SessionLocal() as db:
        cfg=parse_layout(db.get(OmrLayout,layout_id).config_json)
    sample_image=client.get(prefix+f'/sheets/{sample["id"]}/image')
    image=cv2.imdecode(np.frombuffer(sample_image.content,np.uint8),cv2.IMREAD_COLOR)
    for x,y in cfg['pdf_fiducials']:
        cx,cy=round(x*image.shape[1]),round(y*image.shape[0])
        assert (image[cy-3:cy+4,cx-3:cx+4]<120).mean()>.8
    printed=client.get(prefix+'/prefilled-omr')
    assert printed.status_code==200,printed.text
    document=pdfium.PdfDocument(printed.content)
    assert len(document)==2
    for i in range(2):
        page=document[i]
        assert page.get_size()==pytest.approx((210*72/25.4,297*72/25.4),abs=.02)
        scan=cv2.cvtColor(np.array(page.render(scale=200/72).to_pil().convert('RGB')),cv2.COLOR_RGB2BGR)
        read=evaluate_image(scan,cfg)
        assert read['roll']==rolls[i] and all(v=='' for v in read['answers'].values()),read['roll']
        page.close()
    document.close()
    artifact('prefilled-custom-A4.pdf',printed.content)
    other=client.post_exam(json={'name':name+' batch upload','exam_date':date.today().isoformat(),'exam_type':'Mock','layout_id':layout_id,'class_name':name,'section':'A','batch':'QA'})
    batch=f'/api/exams/{other.json()["id"]}'
    assert client.put(batch+'/answer-key',json={'key_string':'ABCD'*45}).status_code==200
    uploaded=client.post(batch+'/sheets',files=[('files',('two-student-scan.pdf',printed.content,'application/pdf'))])
    assert uploaded.status_code==200 and len(uploaded.json())==2,uploaded.text
    assert [row['detected_roll'] for row in uploaded.json()]==rolls
    assert client.post(batch+'/evaluate').json()=={'evaluated':2,'errors':[]}
    assert all(row['left_count']==180 and row['raw_score']==0 for row in client.get(batch+'/sheets').json())
    bad_batch=client.post(batch+'/sheets',files=[
        ('files',('broken.pdf',b'not a PDF','application/pdf')),
        ('files',('valid.png',sample_image.content,'image/png')),
    ])
    assert bad_batch.status_code==200,bad_batch.text
    assert [row['status'] for row in bad_batch.json()]==['error','uploaded']
    assert bad_batch.json()[1]['detected_roll']==rolls[0]
    if os.environ.get('OMR_WORKFLOW_ARTIFACT_DIR'):
        # A disposable, synthetic-only copy for browser verification.
        root=Path(os.environ['OMR_WORKFLOW_ARTIFACT_DIR']).parent
        ui_data=root/'ui-data';ui_uploads=root/'ui-uploads'
        ui_data.mkdir(exist_ok=True)
        shutil.copytree(UPLOAD_DIR,ui_uploads,dirs_exist_ok=True)
        with closing(sqlite3.connect(DATA_DIR/'omr.db')) as source,closing(sqlite3.connect(ui_data/'omr.db')) as target:
            source.backup(target)
            for table in ['omr_layouts','exams','exam_sheets','app_settings']:
                fields=[r[1] for r in target.execute('PRAGMA table_info('+table+')') if r[1].endswith('_path')]
                for field in fields:
                    for row_id,value in target.execute('SELECT id,'+field+' FROM '+table).fetchall():
                        if value and str(UPLOAD_DIR) in value:target.execute('UPDATE '+table+' SET '+field+'=? WHERE id=?',(value.replace(str(UPLOAD_DIR),str(ui_uploads)),row_id))
            target.execute('UPDATE app_settings SET processed_images_dir=?',(str(root/'ui-processed'),));target.commit()


def test_multi_page_print_preserves_custom_paper_dimensions():
    from app.omr.a4_pdf import sheets_bgr_to_pdf
    from app.omr.sample_file import pdf_page_images
    pages=[np.full((400,300,3),value,np.uint8) for value in (255,0)]
    blob=sheets_bgr_to_pdf(pages,dpi=100,width_mm=216,height_mm=303)
    document=pdfium.PdfDocument(blob)
    try:
        assert len(document)==2
        for i in range(2):
            page=document[i]
            assert page.get_size()==pytest.approx((216*72/25.4,303*72/25.4),abs=.02)
            page.close()
    finally:
        document.close()
    decoded=[cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR) for data in pdf_page_images(blob,dpi=100)]
    assert len(decoded)==2
    assert decoded[0].mean()>250 and decoded[1].mean()<5
    with pytest.raises(ValueError,match='at least one'):
        sheets_bgr_to_pdf([])
