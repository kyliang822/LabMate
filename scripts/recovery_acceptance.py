"""Synthetic T12 seed and restore assertions. Use only in an isolated acceptance project."""
import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from celery import Celery

from backend.app.async_tasks.publisher import publish_once
from backend.app.async_tasks.service import connect, submit
from scripts.permission_probe import send
from scripts.recover_tasks import recover
from scripts.seed_security import fixture_id
from worker import tasks

ORIGINAL = b'Synthetic recovery exhibit: violet indicator.'
BASE = 'http://127.0.0.1:8000'


def fixture_embedding(chunks):
    return 't12-synthetic', 2, [[1., 0.] for _ in chunks]


def clients(credentials):
    auth = {}
    for actor in ('adminA', 'userB1'):
        status, login = send(BASE, 'POST', '/api/v1/auth/login', {'Content-Type': 'application/json'},
                             json.dumps(credentials['actors'][actor]).encode())
        assert status == 200
        auth[actor] = {'Authorization': 'Bearer ' + login['access_token']}

    def call(method, path, payload=None, actor='adminA', binary=False):
        headers = auth[actor].copy()
        data = None
        if payload is not None:
            headers.update({'Idempotency-Key': uuid4().hex, 'Content-Type': 'application/json'})
            data = json.dumps(payload).encode()
        return send(BASE, method, '/api/v1' + path, headers, data, binary=binary)

    return call


def seed(call):
    with connect() as db:
        admin = db.execute('SELECT * FROM app_users WHERE id=%s', (fixture_id('adminA'),)).fetchone()
        device = uuid4()
        db.execute('INSERT INTO devices (id,lab_id,name) VALUES (%s,%s,%s)',
                   (device, admin['lab_id'], 'T12 synthetic device'))
    tasks.embed_chunks = fixture_embedding
    original_task = submit(admin, device, uuid4().hex, ORIGINAL, '.txt', uuid4())
    assert tasks.process_material(original_task) == 'ready'
    pending = submit(admin, device, uuid4().hex, b'Synthetic retained background task.', '.txt', uuid4())
    with connect() as db:
        # Model a delivery previously acknowledged by the source broker and then lost with that broker.
        db.execute("UPDATE async_tasks SET created_at=now()-interval '1 hour' WHERE id=%s", (pending,))
        db.execute('UPDATE task_outbox SET published_at=now() WHERE task_id=%s', (pending,))
        db.execute('UPDATE task_outbox SET published_at=now() WHERE task_id=%s', (original_task,))

    def confirm(path, arguments):
        status, draft = call('POST', path, arguments)
        assert status == 201
        code, result = call('POST', f"/action-drafts/{draft['draft_id']}/confirm",
                            {'confirmation_token': draft['confirmation_token']})
        assert code == 200
        return result

    now = datetime.now(timezone.utc)
    reservation = confirm('/reservations', {'device_id': str(device),
        'start_at': (now + timedelta(days=2)).isoformat(), 'end_at': (now + timedelta(days=2, hours=1)).isoformat()})
    order = confirm('/work-orders', {'device_id': str(device), 'symptom': 'Synthetic unreadable display',
                                     'troubleshooting': 'Synthetic initial survey'})
    path = f"/work-orders/{order['work_order_id']}"
    status, updated = call('PATCH', path + '/status', {'version': 1, 'status': 'in_progress'})
    assert status == 200 and updated['version'] == 2
    status, task = call('GET', f'/tasks/{original_task}')
    assert status == 200 and task['status'] == 'ready'
    return {'reservation': reservation['reservation_id'], 'order': order['work_order_id'],
            'ready_task': str(original_task), 'pending_task': str(pending),
            'material': task['material_id'], 'device': str(device)}


def verify(call, ids):
    checks = {}

    def require(name, valid):
        checks[name] = bool(valid)
        assert valid, name

    require('login_both_labs', True)  # clients() required actual HTTP login for both.
    path = f"/materials/{ids['material']}/versions/1/original"
    code, original = call('GET', path, binary=True)
    require('original_byte_match', code == 200 and original == ORIGINAL)
    require('original_same_path_cross_lab_404', call('GET', path, actor='userB1', binary=True)[0] == 404)
    search = '/search?q=' + quote('violet indicator')
    code, found = call('GET', search)
    require('ready_version_search', code == 200 and [x['material_id'] for x in found['items']] == [ids['material']])
    require('cross_lab_search_empty', call('GET', search, actor='userB1')[1]['items'] == [])
    code, rows = call('GET', '/reservations')
    require('active_reservation', code == 200 and any(r['reservation_id'] == ids['reservation']
                and r['device_id'] == ids['device'] and r['status'] == 'active' for r in rows['items']))
    require('reservation_cross_lab_empty', call('GET', '/reservations', actor='userB1')[1]['items'] == [])
    code, order = call('GET', f"/work-orders/{ids['order']}")
    require('work_order_and_history', code == 200 and order['device_id'] == ids['device']
            and order['version'] == 2 and [row['version'] for row in order['history']] == [1, 2])
    require('work_order_cross_lab_404', call('GET', f"/work-orders/{ids['order']}", actor='userB1')[0] == 404)
    require('task_cross_lab_404', call('GET', f"/tasks/{ids['ready_task']}", actor='userB1')[0] == 404)
    with connect() as db:
        vector = db.execute('SELECT embedding::text AS vector FROM searchable_chunks WHERE material_id=%s',
                            (ids['material'],)).fetchone()
        audit = db.execute('''SELECT a.request_id,d.consumed_at FROM reservation_audit a
                              JOIN reservation_drafts d ON d.id=a.draft_id WHERE a.reservation_id=%s''',
                           (ids['reservation'],)).fetchone()
        work_order_audit = db.execute('''SELECT a.request_id,d.consumed_at FROM work_order_audit a
                              JOIN reservation_drafts d ON d.id=a.draft_id
                              WHERE a.work_order_id=%s AND a.version=1''', (ids['order'],)).fetchone()
    require('vector_restored', vector['vector'] == '[1,0]')
    require('reservation_and_repair_audit_link',
            all(row and row['request_id'] and row['consumed_at'] for row in (audit, work_order_audit)))
    broker = Celery('t12-recovery', broker=os.environ['CELERY_BROKER_URL'])
    require('restored_pending_task', call('GET', f"/tasks/{ids['pending_task']}")[1]['status'] == 'queued')
    require('recovered_outbox', recover(apply=True) == [{'task_id': ids['pending_task'], 'action': 'requeued'}])
    require('published_to_fresh_redis', publish_once(broker) and not publish_once(broker))
    task_path = f"/tasks/{ids['pending_task']}"
    until = time.monotonic() + 30
    while time.monotonic() < until:
        state = call('GET', task_path)[1]['status']
        if state in ('ready', 'failed'):
            break
        time.sleep(.5)
    require('worker_processed_restored_job', state == 'ready')
    with connect() as db:
        count = db.execute("""SELECT count(*) AS n FROM task_audit WHERE task_id=%s AND action='material.ready'""",
                           (ids['pending_task'],)).fetchone()['n']
    require('single_ready_audit', count == 1)
    return {'checks': checks, 'original_sha256': hashlib.sha256(ORIGINAL).hexdigest(),
            'embedding': 'deterministic substituted provider; actual pgvector/Redis/Celery'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('seed', 'verify', 'worker'))
    parser.add_argument('--credentials', type=Path)
    parser.add_argument('--ids', type=Path)
    args = parser.parse_args()
    if args.mode == 'worker':
        tasks.embed_chunks = fixture_embedding
        tasks.app.worker_main(['worker', '-Q', 'materials', '--pool=solo', '--loglevel=WARNING'])
        return
    call = clients(json.loads(args.credentials.read_text(encoding='utf-8')))
    if args.mode == 'seed':
        args.ids.write_text(json.dumps(seed(call)), encoding='utf-8')
    else:
        print(json.dumps(verify(call, json.loads(args.ids.read_text(encoding='utf-8'))), indent=2))


if __name__ == '__main__':
    main()
