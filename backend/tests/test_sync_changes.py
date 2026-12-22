import json

import pytest
from fastapi import HTTPException

from app import academic_sync as sync
from app.sync_changes import compare
from test_academic_sync import copies, sql


def test_changes_show_equal_count_edits_distinct_ids_and_media():
    local = {
        'tables': {'app_users': [{'id': 1, 'password_hash': 'local-secret'}, {'id': 2}]},
        'identities': {'students': [{'id': 1, 'roll_no': 'private-roll'}]},
        'files': {'same.pdf': {}, 'office.png': {}},
    }
    website = {
        'tables': {'app_users': [{'id': 1, 'password_hash': 'website-secret'}, {'id': 3}]},
        'identities': {'students': [{'id': 1, 'roll_no': 'other-roll'}]},
        'files': {'same.pdf': {}, 'site.png': {}},
    }
    result = compare(local, website)
    assert result['tables'] == [{
        'table': 'app_users', 'local_only': 1, 'website_only': 1, 'modified': 1,
        'examples': {'local_only': [[2]], 'website_only': [[3]], 'modified': [[1]]},
        'fields': ['password_hash'],
    }]
    assert result['related'] == [{'table': 'students', 'local_only': 0, 'website_only': 0, 'modified': 1}]
    assert result['files'] == {'local_only': 1, 'website_only': 1}
    encoded = json.dumps(result)
    assert not any(secret in encoded for secret in ('local-secret', 'website-secret', 'private-roll', 'other-roll', 'office.png'))


@pytest.mark.parametrize('track,stale', [(True, False), (False, False), (True, True)])
def test_check_uses_existing_receiver_routes_and_never_applies(copies, monkeypatch, track, stale):
    groups = ['masters', 'syllabus']
    with copies('website'):
        sql("UPDATE subjects SET code='WEB' WHERE id=1")
        identity = sync.instance_id()
        website_before = sync.manifest(groups)
    requested = []
    seen = []

    class Website:
        def close(self):
            pass

        def request(self, method, path, body):
            requested.append(path.rsplit('/', 1)[-1])
            with copies('website'):
                if path.endswith('/manifest'):
                    return {'instance': identity, 'groups': sync.manifest(body['groups'])}
                if path.endswith('/snapshot'):
                    doc, _ = sync.snapshot(body['group'])
                    if stale:
                        doc['tables']['subjects'][0]['code'] = 'another edit'
                    return doc
                pytest.fail(f'Unexpected sync request: {path}')

    with copies('local'):
        before = sync.manifest(groups)
        monkeypatch.setattr(sync, 'remote_connection', lambda: (Website(), {'instance': identity}))
        original_progress = sync.progress

        def progress(phase, **details):
            seen.append((phase, details))
            original_progress(phase, **details)

        monkeypatch.setattr(sync, 'progress', progress)
        if stale:
            with pytest.raises(HTTPException, match='Website records changed'):
                sync.preview(groups, track=track)
            assert sync.read_private('preview.json') is None
        else:
            result = sync.preview(groups, track=track)
            assert result['rows'][0]['action'] == 'review'
            assert result['rows'][1]['action'] == 'same'
            assert 'changes' not in result['rows'][1]
            assert sync.read_private('preview.json')['id'] == result['id']
            assert seen[-1][1] == {'step_done': 2, 'step_total': 2, 'complete': True}
            if track:
                assert result['rows'][0]['changes']['tables'][0]['fields'] == ['code']
            else:
                assert 'changes' not in result['rows'][0]
        assert sync.manifest(groups) == before
    with copies('website'):
        assert sync.manifest(groups) == website_before
    assert requested == (['manifest', 'snapshot'] if track else ['manifest'])


def test_progress_is_tagged_for_the_request_and_switches_to_byte_counts(copies):
    with copies('local'):
        token = sync.PROGRESS_ID.set('test-operation')
        try:
            sync.progress('Comparing records', step_done=1, step_total=3)
            comparing = sync.read_private('progress.json')
            assert comparing['operation_id'] == 'test-operation' and comparing['step_done'] == 1
            sync.progress('Transferring files', bytes=500, total_bytes=1000)
            transferring = sync.read_private('progress.json')
            assert transferring['operation_id'] == 'test-operation'
            assert transferring['bytes'] == 500 and 'step_done' not in transferring
        finally:
            sync.PROGRESS_ID.reset(token)
