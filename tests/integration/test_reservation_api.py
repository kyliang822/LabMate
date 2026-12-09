import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import ExclusionViolation, NotNullViolation

from backend.app.async_tasks.service import connect
from backend.app.main import app
from backend.app.services.action_drafts import confirm, credential
from backend.app.services.reservation_service import apply_draft


@pytest.fixture
def booking(setup):
    tokens, _, _, users = setup
    device, owner, colleague = uuid4(), uuid4(), uuid4()
    with connect() as db:
        admin = db.execute('SELECT * FROM app_users WHERE id=%s', (users[0],)).fetchone()
        lab = admin['lab_id']
        db.execute('INSERT INTO devices (id,lab_id,name) VALUES (%s,%s,%s)', (device, lab, 'Fictional scope'))
        actors = {'admin': tokens[0], 'foreign': tokens[1]}
        for name, user in [('owner', owner), ('colleague', colleague)]:
            actors[name] = uuid4().hex
            db.execute("INSERT INTO app_users (id,lab_id,role) VALUES (%s,%s,'user')", (user, lab))
            db.execute("INSERT INTO access_tokens VALUES (%s,%s,now()+interval '1 hour')",
                       (hashlib.sha256(actors[name].encode()).hexdigest(), user))

    def request(method, path, who='owner', key=None, payload=None):
        headers = {'Authorization': 'Bearer ' + actors[who]} if who else {}
        if key is not None:
            headers['Idempotency-Key'] = key
        with TestClient(app) as client:
            return client.request(method, '/api/v1' + path, headers=headers, json=payload)

    try:
        yield request, device, owner, lab
    finally:
        with connect() as db:
            db.execute('DELETE FROM engineering_audit WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM conversations WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM reservation_audit WHERE lab_id=%s', (lab,))
            db.execute('DELETE FROM reservation_commands WHERE lab_id=%s', (lab,))
            db.execute('DELETE FROM reservation_drafts WHERE lab_id=%s', (lab,))
            db.execute('DELETE FROM reservations WHERE lab_id=%s', (lab,))
            db.execute('DELETE FROM device_audit WHERE lab_id=%s', (lab,))
            db.execute('DELETE FROM access_tokens WHERE user_id=ANY(%s)', ([owner, colleague],))
            db.execute('DELETE FROM app_users WHERE id=ANY(%s)', ([owner, colleague],))
            db.execute('DELETE FROM devices WHERE id=%s', (device,))


def window(device, start=None, minutes=30):
    start = start or (datetime.now(timezone.utc) + timedelta(hours=2))
    return {'device_id': str(device), 'start_at': start.isoformat(),
            'end_at': (start + timedelta(minutes=minutes)).isoformat()}


def draft(request, data, key=None):
    response = request('POST', '/reservations', key=key or uuid4().hex, payload=data)
    assert response.status_code == 201, response.text
    return response.json()


def consume(request, item, key=None, who='owner', payload=None):
    return request('POST', '/action-drafts/' + item['draft_id'] + '/confirm', who=who,
                   key=key or uuid4().hex,
                   payload=payload if payload is not None else {'confirmation_token': item['confirmation_token']})


def test_confirm_create_cancel_and_replay(booking):
    request, device, owner, lab = booking
    payload = window(device)
    create_key, confirm_key = uuid4().hex, uuid4().hex
    item = draft(request, payload, create_key)
    assert item['preview']['device_name'] == 'Fictional scope'
    equivalent = {**payload, 'start_at': datetime.fromisoformat(payload['start_at'])
                  .astimezone(timezone(timedelta(hours=8))).isoformat()}
    assert draft(request, equivalent, create_key) == item
    assert request('GET', '/reservations').json() == {'items': []}
    assert request('POST', '/reservations', key=create_key,
                   payload={**payload, 'end_at': (datetime.fromisoformat(payload['end_at']) +
                                                 timedelta(hours=1)).isoformat()}).status_code == 409
    created = consume(request, item, confirm_key)
    assert created.status_code == 200
    row = created.json()
    assert row['user_id'] == str(owner) and row['device_id'] == str(device) and row['status'] == 'active'
    assert datetime.fromisoformat(row['start_at']) == datetime.fromisoformat(payload['start_at'])
    assert datetime.fromisoformat(row['end_at']) == datetime.fromisoformat(payload['end_at'])
    assert consume(request, item, confirm_key).json() == row
    assert consume(request, item).json()['code'] == 'draft_expired_or_consumed'
    another = draft(request, payload)
    assert consume(request, another, confirm_key).json()['code'] == 'idempotency_conflict'
    cancel_path = '/reservations/' + row['reservation_id'] + '/cancel'
    cancellation = request('POST', cancel_path, key=uuid4().hex, payload={}).json()
    assert request('GET', '/reservations').json()['items'][0]['status'] == 'active'
    cancel_key = uuid4().hex
    cancelled = consume(request, cancellation, cancel_key)
    assert cancelled.status_code == 200 and cancelled.json()['status'] == 'cancelled'
    assert consume(request, cancellation, cancel_key).json() == cancelled.json()
    assert consume(request, item, confirm_key).json() == row
    assert request('POST', cancel_path, key=uuid4().hex, payload={}).status_code == 409
    assert consume(request, another).status_code == 200
    with connect() as db:
        audit = db.execute('SELECT operation,actor_id FROM reservation_audit WHERE lab_id=%s ORDER BY id',
                           (lab,)).fetchall()
        assert [(entry['operation'], entry['actor_id']) for entry in audit] == [
            ('create', owner), ('cancel', owner), ('create', owner)]


def test_scope_confirmation_and_no_side_effects(booking):
    request, device, _, lab = booking
    payload = window(device)
    assert request('GET', '/devices', who=None).status_code == 401
    assert request('POST', '/reservations', payload=payload).status_code == 422
    assert request('POST', '/reservations', who='foreign', key='foreign', payload=payload).status_code == 404
    assert request('GET', '/devices', who='foreign').json()['items'][0]['device_id'] != str(device)
    item = draft(request, payload)
    for who in ('foreign', 'colleague', 'admin'):
        assert consume(request, item, who=who).json()['code'] == 'not_found'
    assert consume(request, item, payload={}).status_code == 422
    assert consume(request, item, payload={'confirmation_token': '0' * 64}).status_code == 403
    assert consume(request, item, payload={'confirmation_token': item['confirmation_token'],
                                           'device_id': str(uuid4())}).status_code == 422
    with connect() as db:
        expired = db.execute('''UPDATE reservation_drafts SET expires_at=now()-interval '1 minute'
            WHERE id=%s RETURNING *''', (item['draft_id'],)).fetchone()
        expired_token = credential(db, expired)
    assert consume(request, item, payload={'confirmation_token': expired_token}).status_code == 409
    fresh = draft(request, payload)
    with connect() as db:
        db.execute('UPDATE devices SET available=false WHERE id=%s', (device,))
    assert consume(request, fresh).json()['code'] == 'device_unavailable'
    with connect() as db:
        assert db.execute('SELECT count(*) n FROM reservations WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0
        assert db.execute('SELECT count(*) n FROM reservation_audit WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0


def test_adjacent_overlapping_and_concurrent_database_constraint(booking):
    request, device, owner, lab = booking
    start = datetime.now(timezone.utc) + timedelta(hours=2)
    payload = window(device, start)
    first = draft(request, payload)
    second = draft(request, window(device, start + timedelta(minutes=15)))
    barrier = Barrier(2)

    def confirm_together(item):
        barrier.wait(timeout=10)
        return consume(request, item)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(confirm_together, (first, second)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert next(response.json()['code'] for response in responses if response.status_code == 409) == 'reservation_overlap'
    adjacent = draft(request, window(device, datetime.fromisoformat(winner['end_at'])))
    assert consume(request, adjacent).status_code == 200
    with pytest.raises(ExclusionViolation) as caught, connect() as db:
        db.execute('''INSERT INTO reservations (id,lab_id,device_id,user_id,start_at,end_at)
            VALUES (%s,%s,%s,%s,%s,%s)''', (uuid4(), lab, device, owner, winner['start_at'], winner['end_at']))
    assert caught.value.diag.constraint_name == 'reservations_no_overlap'
    with connect() as db:
        assert db.execute("SELECT count(*) n FROM reservations WHERE lab_id=%s AND status='active'",
                          (lab,)).fetchone()['n'] == 2
        assert db.execute('SELECT count(*) n FROM reservation_audit WHERE lab_id=%s', (lab,)).fetchone()['n'] == 2


def test_admin_cancellation_and_started_guard(booking):
    request, device, owner, lab = booking
    row = consume(request, draft(request, window(device))).json()
    path = '/reservations/' + row['reservation_id'] + '/cancel'
    assert request('GET', '/reservations', who='colleague').json() == {'items': []}
    for who in ('colleague', 'foreign'):
        assert request('POST', path, who=who, key=uuid4().hex, payload={}).status_code == 404
    assert request('POST', path, who='admin', key='admin-empty', payload={}).status_code == 422
    response = request('POST', path, who='admin', key='admin-cancel', payload={'reason': 'Maintenance'})
    assert response.status_code == 201
    assert consume(request, response.json(), who='admin').json()['status'] == 'cancelled'
    past_id = uuid4()
    with connect() as db:
        assert db.execute("SELECT reason FROM reservation_audit WHERE lab_id=%s AND operation='cancel'",
                          (lab,)).fetchone()['reason'] == 'Maintenance'
        db.execute('''INSERT INTO reservations (id,lab_id,device_id,user_id,start_at,end_at)
            VALUES (%s,%s,%s,%s,now()-interval '10 minutes',now()+interval '10 minutes')''',
            (past_id, lab, device, owner))
    assert request('POST', f'/reservations/{past_id}/cancel', key='past', payload={}).status_code == 409


def test_success_audit_failure_rolls_back_confirmation(booking):
    request, device, owner, lab = booking
    item = draft(request, window(device))
    actor = {'id': owner, 'lab_id': lab, 'role': 'user'}
    with pytest.raises(NotNullViolation):
        confirm(actor, item['draft_id'], item['confirmation_token'], 'rollback', None, {'create': apply_draft})
    with connect() as db:
        assert db.execute('SELECT consumed_at FROM reservation_drafts WHERE id=%s',
                          (item['draft_id'],)).fetchone()['consumed_at'] is None
        assert db.execute('SELECT count(*) n FROM reservations WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0
    assert consume(request, item, 'rollback').status_code == 200

def test_concurrent_replay_returns_same_response_and_one_audit(booking):
    request, device, _, lab = booking
    item = draft(request, window(device))
    barrier = Barrier(2)

    def retry(_):
        barrier.wait(timeout=10)
        return consume(request, item, 'concurrent-retry')

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(retry, range(2))
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    with connect() as db:
        assert db.execute('SELECT count(*) n FROM reservations WHERE lab_id=%s', (lab,)).fetchone()['n'] == 1
        assert db.execute('SELECT count(*) n FROM reservation_audit WHERE lab_id=%s', (lab,)).fetchone()['n'] == 1


def test_confirmation_binds_server_preview_and_rechecks_started_time(booking):
    request, device, _, lab = booking
    terms = window(device)
    item = draft(request, terms, 'immutable-draft')
    with connect() as db:
        db.execute("""UPDATE reservation_drafts SET parameters=parameters || '{"unexpected":true}'::jsonb
            WHERE id=%s""", (item['draft_id'],))
    assert consume(request, item).json()['code'] == 'invalid_confirmation'
    assert request('POST', '/reservations', key='immutable-draft', payload=terms).json()['code'] == 'draft_changed'
    row = consume(request, draft(request, terms)).json()
    cancel_path = '/reservations/' + row['reservation_id'] + '/cancel'
    cancellation = request('POST', cancel_path, key='cancel-before-start', payload={}).json()
    with connect() as db:
        db.execute("UPDATE reservations SET start_at=now()-interval '1 minute' WHERE id=%s",
                   (row['reservation_id'],))
    assert consume(request, cancellation).json()['code'] == 'reservation_not_cancellable'
    assert request('GET', '/reservations').json()['items'][0]['status'] == 'active'
    with connect() as db:
        assert db.execute('SELECT count(*) n FROM reservation_audit WHERE lab_id=%s', (lab,)).fetchone()['n'] == 1
