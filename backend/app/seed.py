from __future__ import annotations

import json
import os

from sqlalchemy.orm import Session

from .models import AppUser, OmrLayout, Subject
from .omr.layouts import BUILTIN_LAYOUTS
from .security import hash_password


def seed_reference_data(db: Session) -> None:
    # Startup adds missing reference data; it must never delete or recalibrate saved work.
    if db.query(Subject).count() == 0:
        for name, code in (
            ("Physics", "PHY"),
            ("Chemistry", "CHE"),
            ("Biology", "BIO"),
            ("Mathematics", "MAT"),
            ("English", "ENG"),
            ("Paper", "PAP"),
        ):
            db.add(Subject(name=name, code=code))
        db.commit()

    existing = {row.slug for row in db.query(OmrLayout).all()}
    for layout in BUILTIN_LAYOUTS:
        if layout["slug"] in existing:
            continue
        db.add(
            OmrLayout(
                slug=layout["slug"],
                name=layout["name"],
                description=layout["description"],
                total_questions=layout["total_questions"],
                options=layout["options"],
                config_json=json.dumps(layout),
                is_builtin=True,
                is_finalized=True,
            )
        )
    db.commit()

    if db.query(AppUser).filter(AppUser.username == "admin").one_or_none() is None:
        # Without OMR_ADMIN_PASSWORD the bootstrap account keeps the well-known
        # password so a new install is reachable, but it cannot be used for
        # anything until the password is changed.
        configured = (os.environ.get("OMR_ADMIN_PASSWORD") or "").strip()
        db.add(
            AppUser(
                username="admin",
                password_hash=hash_password(configured or "admin"),
                display_name="Administrator",
                role="admin",
                is_active=True,
                must_change_password=not configured,
            )
        )
        db.commit()
