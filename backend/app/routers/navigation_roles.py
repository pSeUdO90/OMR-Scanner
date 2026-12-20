import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import AppUser
from ..security import require_admin
from ..academic import lock_for_change
from ..academic_models import AcademicDocument
from ..navigation_access import DOCUMENT, ROLES, GROUPS, PATHS, PROTECTED, navigation_state

router = APIRouter(prefix='/api/role-navigation', tags=['roles'])

class NavigationIn(BaseModel):
    revision: int = Field(ge=0)
    hidden: dict[str, list[str]]

@router.get('')
def read(_: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    return {**navigation_state(db), 'groups': GROUPS, 'roles': list(ROLES), 'protected': sorted(PROTECTED)}

@router.put('')
def save(payload: NavigationIn, _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    if set(payload.hidden) != set(ROLES):
        raise HTTPException(400, 'Provide settings for all four roles')
    if any(len(paths) > len(PATHS) or any(path not in PATHS for path in paths) for paths in payload.hidden.values()):
        raise HTTPException(400, 'Unknown submenu')
    if PROTECTED.intersection(payload.hidden['admin']):
        raise HTTPException(400, 'Administrator recovery menus must remain visible')
    lock_for_change(db)
    row = db.get(AcademicDocument, DOCUMENT)
    if payload.revision != (row.revision if row else 0):
        raise HTTPException(409, 'Role visibility changed elsewhere. Reload before saving.')
    if row is None:
        row = AcademicDocument(name=DOCUMENT, revision=0, body='{}'); db.add(row)
    row.body = json.dumps({role: sorted(set(payload.hidden[role])) for role in ROLES})
    row.revision += 1
    db.commit()
    return {**navigation_state(db), 'groups': GROUPS, 'roles': list(ROLES), 'protected': sorted(PROTECTED)}
