from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from psycopg.errors import NotNullViolation

from backend.app.async_tasks.service import connect
from backend.app.services import action_drafts, work_order_service
from tests.integration.test_reservation_api import booking  # noqa: F401


@pytest.fixture
def repair(booking):  # noqa: F811
    request, device, owner, lab = booking
    yield request, device, owner, lab
    with connect() as db:
        db.execute('DELETE FROM work_order_audit WHERE work_order_id IN (SELECT id FROM work_orders WHERE lab_id=%s)',
                   (lab,))
        db.execute('DELETE FROM work_orders WHERE lab_id=%s', (lab,))


def prepare(request, device, key=None):
    response = request('POST', '/work-orders', key=key or uuid4().hex,
                       payload={'device_id': str(device), 'symptom': 'No display', 'troubleshooting': 'Checked power'})
    assert response.status_code == 201, response.text
    return response.json()


def confirm(request, draft, key=None, who='owner', payload=None):
    body = {'confirmation_token': draft['confirmation_token']} if payload is None else payload
    return request('POST', '/action-drafts/'+draft['draft_id']+'/confirm',
                   who=who, key=key or uuid4().hex, payload=body)


def ticket(request, device):
    result = confirm(request, prepare(request, device))
    assert result.status_code == 200
    return '/work-orders/' + result.json()['work_order_id']


def patch(request, path, version, status, who='admin', key=None, **fields):
    return request('PATCH', path + '/status', who=who, key=key or uuid4().hex,
                   payload={'version': version, 'status': status, **fields})


def test_confirmation_required_replay_and_scope(repair):
    request, device, owner, _ = repair
    d = prepare(request, device, 'draft-key')
    assert prepare(request, device, 'draft-key') == d
    altered = request('POST', '/work-orders', key='draft-key',
                      payload={'device_id': str(device), 'symptom': 'Changed', 'troubleshooting': 'None'})
    assert altered.status_code == 409
    preview = d['preview']
    assert preview['device_name'] == 'Fictional scope' and preview['symptom'] == 'No display'
    assert preview['troubleshooting'] == 'Checked power'
    assert request('GET', '/work-orders').json() == {'items': []}
    assert confirm(request, d, payload={}).status_code == 422
    assert confirm(request, d, payload={'confirmation_token': '0' * 64}).status_code == 403
    for who in ('foreign', 'colleague', 'admin'):
        assert confirm(request, d, who=who).status_code == 404
    created = confirm(request, d, 'confirm-key')
    assert created.status_code == 200
    order = created.json()
    assert order['user_id'] == str(owner) and order['status'] == 'pending' and order['version'] == 1
    assert confirm(request, d, 'confirm-key').json() == order
    assert confirm(request, d).status_code == 409
    path = '/work-orders/' + order['work_order_id']
    assert patch(request, path, 1, 'in_progress', who='owner').status_code == 403
    for who in ('colleague', 'foreign'):
        assert request('GET', path, who=who).status_code == 404
        assert patch(request, path, 1, 'in_progress', who=who).status_code == 404
        assert request('GET', '/work-orders', who=who).json() == {'items': []}
    assert request('GET', path, who='admin').json()['history'][0]['to_status'] == 'pending'
    assert len(request('GET', '/work-orders').json()['items']) == 1


def test_overview_expiry_tampering_and_device_scope(repair):
    request, device, _, lab = repair
    assert request('POST', '/work-orders', who='foreign', key='foreign',
                   payload={'device_id': str(device), 'symptom': 'No display', 'troubleshooting': 'None'}).status_code == 404
    d = prepare(request, device, 'untampered')
    expired = prepare(request, device)
    with connect() as db:
        db.execute("""UPDATE reservation_drafts SET parameters=parameters || '{"symptom":"forged"}'::jsonb
            WHERE id=%s""", (d['draft_id'],))
        row = db.execute("UPDATE reservation_drafts SET expires_at=now()-interval '1 minute' WHERE id=%s RETURNING *",
                         (expired['draft_id'],)).fetchone()
        token = action_drafts.credential(db, row)
    assert confirm(request, d).status_code == 403
    assert confirm(request, expired, payload={'confirmation_token': token}).status_code == 409
    with connect() as db:
        assert db.execute('SELECT count(*) n FROM work_orders WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0


def test_all_status_edges_and_immutable_replay(repair):
    request, device, _, _ = repair
    path = ticket(request, device)
    statuses = ('pending', 'in_progress', 'resolved', 'closed')
    snapshots = []
    for version, current in enumerate(statuses, start=1):
        allowed = statuses[version] if version < len(statuses) else None
        for candidate in statuses:
            if candidate != allowed:
                denied = patch(request, path, version, candidate)
                assert denied.status_code == 409 and denied.json()['code'] == 'invalid_work_order_transition'
        actual = request('GET', path).json()
        assert actual['status'] == current and actual['version'] == version and len(actual['history']) == version
        if allowed:
            if allowed in ('resolved', 'closed'):
                assert patch(request, path, version, allowed).status_code == 422
            fields = {'process': 'Replaced fuse', 'resolution': 'Self-test passed'} if allowed == 'resolved' else {}
            if allowed == 'closed':
                fields = {'closing_note': 'Verified by admin'}
            result = patch(request, path, version, allowed, key=f'step-{version}', **fields)
            assert result.status_code == 200, result.text
            snapshots.append(result.json())
    assert patch(request, path, 1, 'in_progress', key='step-1').json() == snapshots[0]
    assert patch(request, path, 2, 'resolved', key='step-1').json()['code'] == 'idempotency_conflict'
    result = request('GET', path).json()
    assert result['assignee_id'] is not None
    assert [item['to_status'] for item in result['history']] == list(statuses)
    assert result['history'][2]['details'] == {'process': 'Replaced fuse', 'resolution': 'Self-test passed'}
    assert result['history'][3]['details'] == {'closing_note': 'Verified by admin'}


def test_two_administrators_cannot_overwrite_same_version(repair):
    request, device, _, lab = repair
    path = ticket(request, device)
    order_id = path.rsplit('/', 1)[-1]
    admins = [uuid4(), uuid4()]
    with connect() as db:
        for admin in admins:
            db.execute("INSERT INTO app_users (id,lab_id,role) VALUES (%s,%s,'admin')", (admin, lab))
    barrier = Barrier(2)

    def update(admin):
        from fastapi import HTTPException

        barrier.wait(timeout=10)
        actor = {'id': admin, 'role': 'admin', 'lab_id': lab}
        try:
            row = work_order_service.update(actor, order_id, {'version': 1, 'status': 'in_progress'},
                                            uuid4().hex, uuid4())
            return 200, row['assignee_id']
        except HTTPException as exc:
            return exc.status_code, exc.detail

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, admins))
        assert sorted(code for code, _ in results) == [200, 409]
        assert (409, 'work_order_version_conflict') in results
        row = request('GET', path).json()
        assert (200, row['assignee_id']) in results
        assert row['version'] == 2 and row['history'][1]['actor_id'] == row['assignee_id']
    finally:
        with connect() as db:
            db.execute('DELETE FROM work_order_audit WHERE work_order_id=%s AND version>1', (order_id,))
            db.execute("UPDATE work_orders SET assignee_id=NULL,status='pending' WHERE id=%s", (order_id,))
            db.execute('DELETE FROM reservation_commands WHERE user_id=ANY(%s)', (admins,))
            db.execute('DELETE FROM app_users WHERE id=ANY(%s)', (admins,))


def test_audit_failure_rolls_back_create_and_update(repair):
    request, device, owner, lab = repair
    d = prepare(request, device)
    actor = {'id': owner, 'lab_id': lab, 'role': 'user'}
    with pytest.raises(NotNullViolation):
        action_drafts.confirm(actor, d['draft_id'], d['confirmation_token'],
                              'audit-rollback', None, {'work_order': work_order_service.apply_draft})
    with connect() as db:
        assert db.execute('SELECT consumed_at FROM reservation_drafts WHERE id=%s',
                          (d['draft_id'],)).fetchone()['consumed_at'] is None
        admin = db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'", (lab,)).fetchone()
    assert request('GET', '/work-orders').json() == {'items': []}
    result = confirm(request, d, 'audit-rollback').json()
    path = '/work-orders/' + result['work_order_id']
    with pytest.raises(NotNullViolation):
        work_order_service.update(admin, result['work_order_id'],
                                  {'version': 1, 'status': 'in_progress'}, 'update-rollback', None)
    row = request('GET', path).json()
    assert row['version'] == 1 and row['status'] == 'pending' and len(row['history']) == 1
    assert patch(request, path, 1, 'in_progress', key='update-rollback').status_code == 200


def test_natural_language_note_creates_unconsumed_draft(repair):
    request, device, _, lab = repair
    payload = {'device_id': str(device), 'note': '请立即报修，仪表屏幕不亮。\n已做排查：检查了外部连接。'}
    path = '/work-orders/draft-from-note'
    assert request('POST', path, key='bad-fields', payload={**payload, 'confirmed': True}).status_code == 422
    assert request('POST', path, who='foreign', key='foreign-note', payload=payload).status_code == 404
    preview = request('POST', path, key='note-only', payload=payload)
    assert preview.status_code == 201, preview.text
    draft = preview.json()
    assert draft['preview']['symptom'] == '请立即报修，仪表屏幕不亮。'
    assert draft['preview']['troubleshooting'] == '检查了外部连接。'
    assert request('POST', path, key='note-only', payload=payload).json() == draft
    assert confirm(request, draft, payload={}).status_code == 422
    with connect() as db:
        row = db.execute('SELECT consumed_at FROM reservation_drafts WHERE id=%s', (draft['draft_id'],)).fetchone()
        assert row == {'consumed_at': None}
        assert db.execute('SELECT count(*) n FROM work_orders WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0
        assert db.execute('SELECT count(*) n FROM work_order_audit WHERE draft_id=%s',
                          (draft['draft_id'],)).fetchone()['n'] == 0
    confirmed = confirm(request, draft)
    assert confirmed.status_code == 200 and confirmed.json()['symptom'] == draft['preview']['symptom']
