import os
import tempfile
from pathlib import Path

# These tests create and delete users, exams and sheets, so they get their own
# database and upload directory. Without this they run against the data the app
# is serving, and a run can take real records with it.
_storage = tempfile.TemporaryDirectory(prefix="omr-tests-")
_SANDBOX = Path(_storage.name)
os.environ["OMR_DATA_DIR"] = str(_SANDBOX / "data")
os.environ["OMR_UPLOAD_DIR"] = str(_SANDBOX / "uploads")

# Seeding only forces a password change when no admin password is configured,
# so declaring one here keeps a freshly created test database usable.
os.environ.setdefault("OMR_ADMIN_PASSWORD", "admin")

from fastapi.testclient import TestClient as FastAPITestClient  # noqa: E402

from app.main import app  # noqa: E402


def pytest_sessionfinish(session, exitstatus):
    from app.database import engine
    engine.dispose()
    _storage.cleanup()


class TestClient(FastAPITestClient):
    """Logs in as admin so existing API tests keep working."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            res = super().post("/api/auth/login", json={"username": "admin", "password": "admin"})
            token = (res.json() or {}).get("token") if res.status_code == 200 else None
            if token:
                self.headers.update({"Authorization": f"Bearer {token}"})
        except Exception:
            pass

    def post_exam(self, *, json):
        """Create an exam in workflows that don't exercise syllabus selection."""
        from app.database import SessionLocal
        from app.syllabus_models import Curriculum

        payload = dict(json)
        if "syllabus_id" not in payload:
            with SessionLocal() as db:
                identity = "workflow test syllabus\x1f\x1fqa"
                syllabus = db.query(Curriculum).filter_by(identity_key=identity).one_or_none()
                if syllabus is None:
                    syllabus = Curriculum(name="Workflow test syllabus", version="QA", identity_key=identity)
                    db.add(syllabus)
                    db.commit()
                payload["syllabus_id"] = syllabus.id
        return self.post("/api/exams", json=payload)


import pytest

@pytest.fixture(scope='session',autouse=True)
def authorised_test_machine():
    """Device policy has separate tests; API tests always use an isolated authorised device."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.machine_license.require_licensed_machine", lambda *args, **kwargs: None)
        patch.setattr("app.online_tagging.CONFIG_PATH", _SANDBOX / "online-tagging.json")
        # Legacy workflow fixtures use these classes. Register them explicitly,
        # just as an administrator now does in Classes & Sections.
        from app.academic import AcademicClass,AcademicSection,key
        from app.database import SessionLocal
        with SessionLocal() as db:
            for name in ['10','11','12']:
                row=db.query(AcademicClass).filter_by(name_key=key(name)).first()
                if not row:row=AcademicClass(name=name,name_key=key(name));db.add(row);db.flush()
                for section in ['A','B']:
                    if not db.query(AcademicSection).filter_by(class_key=row.id,name_key=key(section)).first():
                        db.add(AcademicSection(class_id=row.id,class_key=row.id,name=section,name_key=key(section)))
            db.commit()
        yield
