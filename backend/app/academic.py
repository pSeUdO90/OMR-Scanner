"""Registered classes/sections and reusable exam configuration; existing records stay untouched."""
import json
import unicodedata
from sqlalchemy import ForeignKey,Integer,String,Text,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from fastapi import HTTPException
from sqlalchemy import text
from .database import Base
from .models import Student,Exam

def key(value):return ' '.join(unicodedata.normalize('NFKC',value or '').split()).casefold()
def label(value,limit=40):
    value=' '.join((value or '').split())
    if not value or len(value)>limit or ',' in value:raise HTTPException(400,f'Use a name of 1–{limit} characters without commas.')
    return value

def lock_for_change(db):
    """Keep reference checks and deletion/insertion in the same SQLite writer transaction."""
    if db.bind.dialect.name=='sqlite':
        connection=db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')

class AcademicClass(Base):
    __tablename__='academic_classes'
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(40))
    name_key:Mapped[str]=mapped_column(String(100),unique=True)

class AcademicSection(Base):
    __tablename__='academic_sections'
    __table_args__=(UniqueConstraint('class_key','name_key'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    class_id:Mapped[int|None]=mapped_column(ForeignKey('academic_classes.id'),nullable=True)
    class_key:Mapped[int]=mapped_column(Integer,default=0)
    name:Mapped[str]=mapped_column(String(20))
    name_key:Mapped[str]=mapped_column(String(80))

class ExamTemplate(Base):
    __tablename__='exam_templates'
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(160),unique=True)
    description:Mapped[str]=mapped_column(Text,default='')
    config_json:Mapped[str]=mapped_column(Text)

def seed_existing(db):
    classes={row.name_key:row for row in db.query(AcademicClass).all()}
    sections={(row.class_key,row.name_key) for row in db.query(AcademicSection).all()}
    for model in [Student,Exam]:
        for class_name,section in db.query(model.class_name,model.section).distinct():
            class_id=None
            if key(class_name):
                found=classes.get(key(class_name))
                if found is None:
                    found=AcademicClass(name=class_name,name_key=key(class_name));db.add(found);db.flush();classes[found.name_key]=found
                class_id=found.id
            for name in [part.strip() for part in (section or '').split(',') if part.strip()]:
                entry=(class_id or 0,key(name))
                if entry not in sections:
                    db.add(AcademicSection(class_id=class_id,class_key=class_id or 0,name=name,name_key=key(name)));sections.add(entry)
    db.commit()

def validate_assignment(db,class_name,section,multiple=False):
    lock_for_change(db)
    class_row=None
    if key(class_name):
        class_row=db.query(AcademicClass).filter_by(name_key=key(class_name)).first()
        if not class_row:raise HTTPException(400,'Create this class in Classes & Sections before using it.')
    selected=[part.strip() for part in (section or '').split(',') if part.strip()]
    if not multiple and len(selected)>1:raise HTTPException(400,'Choose one section for a student.')
    query=db.query(AcademicSection)
    if class_row:query=query.filter(AcademicSection.class_key.in_([0,class_row.id]))
    available={row.name_key:row.name for row in query.all()}
    for part in selected:
        if key(part) not in available:raise HTTPException(400,'Create the selected section for this class in Classes & Sections first: '+part)
    return class_row.name if class_row else '',', '.join(dict.fromkeys(available[key(part)] for part in selected))

def class_rows(db):
    sections=db.query(AcademicSection).all()
    return [{'id':row.id,'name':row.name,'sections':[{'id':s.id,'name':s.name} for s in sections if s.class_id==row.id]}
        for row in db.query(AcademicClass).order_by(AcademicClass.name).all()]

def referenced(db,class_name,section=None):
    for model in [Student,Exam]:
        for saved_class,saved_section in db.query(model.class_name,model.section):
            if key(saved_class)!=key(class_name):continue
            if section is None or key(section) in [key(part) for part in (saved_section or '').split(',')]:return True
    for row in db.query(ExamTemplate):
        config=json.loads(row.config_json)
        if key(config.get('class_name'))==key(class_name) and (section is None or key(section) in [key(p) for p in config.get('section','').split(',')]):return True
    return False
