from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field,StrictInt
from sqlalchemy.orm import Session
from typing import Literal
from ..database import get_db
from ..security import require_admin
from .. import online_tagging as service
from .. import online_tag_pull
from ..models import AppUser
from ..syllabus_models import ExamSyllabus

router=APIRouter(prefix='/api/online-tagging',tags=['online-tagging'],dependencies=[Depends(require_admin)])

class ConfigIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    url:str=Field(max_length=500)
    publish_secret:str=Field(default='',max_length=200)
    auto_pull:bool|None=None

class PushIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    components:list[Literal['exams','syllabus','teachers']]=Field(min_length=1,max_length=3)

class ReviewIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    decision:Literal['apply','keep']
    fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_revision:StrictInt=Field(ge=0)

def _configuration(site:service.Site):
    config=service.read_config() if site=='production' else service.read_config('test')
    return {'url':service.publish_url(site),'configured':service.configured(config,site),
            'auto_pull':site=='production' and config.get('auto_pull',True),'site_url':service.SITE_URLS[site]}


@router.get('/config')
def configuration():
    return _configuration('production')

@router.put('/config')
def save_configuration(payload:ConfigIn):
    if payload.url!=service.publish_url('production'):
        raise HTTPException(400,'Use the live tagging site URL for this connection.')
    service.save_config(payload.url,payload.publish_secret,payload.auto_pull)
    return {'ok':True}


@router.get('/test/config')
def test_configuration():
    return _configuration('test')


@router.put('/test/config')
def save_test_configuration(payload:ConfigIn):
    if payload.url!=service.publish_url('test'):
        raise HTTPException(400,'Use the test tagging site URL for this connection.')
    service.save_config(payload.url,payload.publish_secret,False)
    return {'ok':True}

@router.get('/catalog')
def catalog(db:Session=Depends(get_db)):
    return JSONResponse(service.build_catalog(db),headers={'Content-Disposition':'attachment; filename=omr-online-catalog.json'})

@router.post('/push')
def push(db:Session=Depends(get_db)):
    return service.push_catalog(db)

@router.post('/sync')
def sync(payload:PushIn,db:Session=Depends(get_db)):
    # A distinct route keeps newer browsers from doing a full push against an older backend.
    return service.push_catalog(db,payload.components)


@router.post('/test/sync')
def test_sync(payload:PushIn,db:Session=Depends(get_db)):
    # A separate route prevents older servers from mistaking a test sync for a live one.
    return service.push_catalog(db,payload.components,'test')


@router.post('/test/preview')
def preview_test_tags():
    return online_tag_pull.preview_test_tags()


@router.get('/pull/status')
def pull_status():
    return online_tag_pull.pull_status()


@router.post('/pull')
def pull(user:AppUser=Depends(require_admin)):
    return online_tag_pull.pull_once(user.id)


@router.get('/review/{exam_id}')
def reviews(exam_id:int,db:Session=Depends(get_db)):
    rows=online_tag_pull.review_rows(db,exam_id)
    assignment=db.get(ExamSyllabus,exam_id)
    return {'rows':rows,'mapping_revision':assignment.revision if assignment else 0}


@router.post('/review/{exam_id}/{curriculum_id}/{question_no}')
def resolve(exam_id:int,curriculum_id:int,question_no:int,payload:ReviewIn,db:Session=Depends(get_db),
            user:AppUser=Depends(require_admin)):
    online_tag_pull.resolve(db,exam_id,curriculum_id,question_no,payload.decision,payload.fingerprint,
                            payload.expected_revision,user.id)
    return {'ok':True}
