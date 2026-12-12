import json
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Exam, OmrLayout
from app.seed import seed_reference_data


def test_restart_keeps_existing_exams_and_saved_layout_configuration():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        configuration = json.dumps({"total_questions": 180, "roll": {"cols": 6}, "custom": True})
        layout = OmrLayout(slug="process-omr-layout", name="Saved layout", total_questions=180,
                           options="ABCD", config_json=configuration, is_builtin=False)
        db.add(layout)
        db.flush()
        exam = Exam(name="Process OMR Exam", exam_date=date(2026, 11, 28), exam_type="Mock", layout_id=layout.id)
        db.add(exam)
        db.commit()
        exam_id, layout_id = exam.id, layout.id
        for _ in range(2):
            seed_reference_data(db)
            db.expire_all()
            assert db.get(Exam, exam_id).name == "Process OMR Exam"
            assert db.get(OmrLayout, layout_id).config_json == configuration
            assert db.get(OmrLayout, layout_id).is_builtin is False
    engine.dispose()
