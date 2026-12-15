from fastapi import APIRouter,Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy.orm import Session
from ..database import get_db
from ..security import require_admin
from .. import online_tagging as service

router=APIRouter(prefix='/api/online-tagging',tags=['online-tagging'],dependencies=[Depends(require_admin)])

class ConfigIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    url:str=Field(max_length=500)
    publish_secret:str=Field(default='',max_length=200)

@router.get('/config')
def configuration():
    config=service.read_config()
    return {'url':config.get('url',''),'configured':bool(config.get('publish_secret')),'site_url':'https://omr.jeeneetprep.in'}

@router.put('/config')
def save_configuration(payload:ConfigIn):
    service.save_config(payload.url,payload.publish_secret)
    return {'ok':True}

@router.get('/catalog')
def catalog(db:Session=Depends(get_db)):
    return JSONResponse(service.build_catalog(db),headers={'Content-Disposition':'attachment; filename=omr-online-catalog.json'})

@router.post('/push')
def push(db:Session=Depends(get_db)):
    return service.push_catalog(db)
