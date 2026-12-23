import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine

from app import academic_sync as sync
from app.database import Base
from test_academic_sync import copies


def seed(root, username, role, *, roll_no='001', author=None):
    engine = create_engine('sqlite:///' + str(root / 'database/omr.db'))
    try:
        with engine.begin() as db:
            def insert(table, **values):
                db.execute(Base.metadata.tables[table].insert(), values)

            insert('app_users', id=25, username=username, role=role,
                   password_hash='test-only', is_active=True)
            insert('students', id=1, roll_no=roll_no, name='Test student')
            insert('syllabus_curricula', id=1, name='Test syllabus', version='1', identity_key='test')
            insert('syllabus_nodes', id=1, curriculum_id=1, subject_id=1, name='Motion',
                   name_key='motion', level='chapter')
            if author is not None:
                insert('student_study_actions', id=7, student_id=1, node_id=1,
                       title='Review motion', created_by=author)
    finally:
        engine.dispose()


def apply_results(document, *, dry_run=False):
    return sync.apply_documents(
        [document], {'results': sync.manifest(['results'])['results']['digest']}, dry_run=dry_run,
    )


def test_results_sync_keeps_both_unrelated_conflicting_logins(copies):
    with copies('local') as office:
        seed(office, 'office-admin', 'admin', author=1)
        document, _ = sync.snapshot('results')
        accounts, _ = sync.snapshot('accounts')
        assert any(row['id'] == 25 for row in document['identities']['app_users'])
    with copies('website') as website:
        seed(website, 'website-user', 'user')
        before = sync.manifest(['accounts'])
        assert apply_results(document, dry_run=True)['preflight']
        with sync.connect_db() as db:
            assert db.execute('SELECT COUNT(*) FROM student_study_actions').fetchone()[0] == 0
        assert apply_results(document)['ok']
        assert sync.manifest(['accounts']) == before
        with sync.connect_db() as db:
            assert db.execute('SELECT id, created_by FROM student_study_actions').fetchone()[:] == (7, 1)
        with pytest.raises(HTTPException, match=r'Record identities differ.*app_users'):
            sync.apply_documents([accounts], {'accounts': before['accounts']['digest']}, dry_run=True)
    with copies('local'):
        with sync.connect_db() as db:
            assert db.execute('SELECT username FROM app_users WHERE id=25').fetchone()[0] == 'office-admin'


@pytest.mark.parametrize(
    ('case', 'status', 'message'),
    [
        ('different_account', 409, r'student_study_actions \(id=7\).*account #25'),
        ('missing_proof', 400, r'student_study_actions \(id=7\).*missing identity proof.*#25'),
        ('different_student', 409, r'Related record identities differ \(students\)'),
    ],
)
def test_results_sync_still_blocks_invalid_references(copies, case, status, message):
    with copies('local') as office:
        seed(office, 'office-admin', 'admin', author=1 if case == 'different_student' else 25)
        document, _ = sync.snapshot('results')
    if case == 'missing_proof':
        document['identities']['app_users'] = [
            row for row in document['identities']['app_users'] if row['id'] != 25
        ]
    with copies('website') as website:
        seed(website, 'website-user', 'user', roll_no='002' if case == 'different_student' else '001')
        before = sync.manifest(['accounts', 'results'])
        with pytest.raises(HTTPException, match=message) as error:
            apply_results(document, dry_run=True)
        assert error.value.status_code == status
        assert sync.manifest(['accounts', 'results']) == before
