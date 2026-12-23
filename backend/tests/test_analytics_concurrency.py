from concurrent.futures import ThreadPoolExecutor

from app.analytics.store import current_settings_row, save_settings
from app.database import SessionLocal


def test_concurrent_settings_writers_create_one_version_and_one_conflict():
    with SessionLocal() as db:
        current = current_settings_row(db)
        expected = current.version if current else 0

    def write(value):
        with SessionLocal() as db:
            try:
                row = save_settings(db, {"rules": {"accuracy_threshold": value}}, author_user_id=None, expected_version=expected)
                return ("saved", row.version)
            except ValueError as exc:
                return ("conflict", str(exc))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (71, 72)))

    assert sorted(item[0] for item in results) == ["conflict", "saved"]
