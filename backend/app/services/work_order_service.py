from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from backend.app.async_tasks.service import connect
from backend.app.services.action_drafts import digest, previous, remember

FIELDS = ('w.id AS work_order_id,w.device_id,w.user_id,w.symptom,w.troubleshooting,'
          'w.status,w.assignee_id,w.version,w.created_at')
NEXT = {'pending': 'in_progress', 'in_progress': 'resolved', 'resolved': 'closed'}


def preview(db, actor, parameters, *, lock=False):
    device = db.execute('SELECT name FROM devices WHERE id=%s AND lab_id=%s AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=devices.id AND deleted_at IS NOT NULL) ' + ('FOR NO KEY UPDATE' if lock else 'FOR SHARE'),
                        (parameters['device_id'], actor['lab_id'])).fetchone()
    # A second statement sees tombstones committed while the device lock waited.
    if db.execute('SELECT 1 FROM device_details WHERE device_id=%s AND deleted_at IS NOT NULL',
                  (parameters['device_id'],)).fetchone():
        raise HTTPException(404, 'not_found')
    if not device:
        raise HTTPException(404, 'not_found')
    return {**parameters, 'device_name': device['name']}


def audit(db, actor, row, old_status, details, request_id, draft_id=None):
    db.execute('''INSERT INTO work_order_audit
        (work_order_id,version,draft_id,actor_id,request_id,from_status,to_status,details)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
        (row['work_order_id'], row['version'], draft_id, actor['id'], request_id,
         old_status, row['status'], Jsonb(details)))


def sync_device(db, actor, device_id, request_id):
    from backend.app.services.device_service import detail
    current = detail(db, actor, device_id)
    unresolved = db.execute("SELECT 1 FROM work_orders WHERE lab_id=%s AND device_id=%s AND status IN ('pending','in_progress') LIMIT 1",
                            (actor['lab_id'], device_id)).fetchone()
    managed = db.execute('SELECT repair_managed FROM device_details WHERE device_id=%s', (device_id,)).fetchone()
    if unresolved and current['available']:
        db.execute("INSERT INTO device_details(device_id,state,repair_managed) VALUES (%s,'maintenance',true) ON CONFLICT(device_id) DO UPDATE SET state='maintenance',repair_managed=true,version=device_details.version+1", (device_id,))
        db.execute('UPDATE devices SET available=false WHERE id=%s', (device_id,))
    elif not unresolved and managed and managed['repair_managed']:
        db.execute("UPDATE device_details SET state='available',repair_managed=false,version=version+1 WHERE device_id=%s", (device_id,))
        db.execute('UPDATE devices SET available=true WHERE id=%s', (device_id,))
    else:
        return
    db.execute("INSERT INTO device_audit(device_id,lab_id,actor_id,request_id,operation,snapshot) VALUES (%s,%s,%s,%s,'update',%s)",
               (device_id, actor['lab_id'], actor['id'], request_id, Jsonb(jsonable_encoder(detail(db, actor, device_id)))))


def apply_draft(db, actor, draft, request_id):
    parameters = draft['parameters']
    preview(db, actor, parameters, lock=True)
    row = db.execute(f'''INSERT INTO work_orders AS w
        (id,lab_id,device_id,user_id,symptom,troubleshooting) VALUES (%s,%s,%s,%s,%s,%s)
        RETURNING {FIELDS}''',
        (uuid4(), actor['lab_id'], parameters['device_id'], actor['id'],
         parameters['symptom'], parameters['troubleshooting'])).fetchone()
    sync_device(db, actor, parameters['device_id'], request_id)
    audit(db, actor, row, None, {}, request_id, draft['id'])
    return row


def scoped(db, actor, order_id, lock=False):
    suffix = ' FOR UPDATE OF w' if lock else ''
    row = db.execute(f'''SELECT {FIELDS},d.name AS device_name FROM work_orders w JOIN devices d ON d.id=w.device_id
        WHERE w.id=%s AND w.lab_id=%s AND (w.user_id=%s OR %s)''' + suffix,
        (order_id, actor['lab_id'], actor['id'], actor['role'] == 'admin')).fetchone()
    if not row:
        raise HTTPException(404, 'not_found')
    return row


def detail(actor, order_id):
    with connect() as db:
        row = scoped(db, actor, order_id)
        row['history'] = db.execute('''SELECT version,actor_id,from_status,to_status,details,occurred_at
            FROM work_order_audit WHERE work_order_id=%s AND version<=%s ORDER BY version''',
            (order_id, row['version'])).fetchall()
        return row


def list_orders(actor, limit):
    with connect() as db:
        return db.execute(f'''SELECT {FIELDS},d.name AS device_name FROM work_orders w JOIN devices d ON d.id=w.device_id
            WHERE w.lab_id=%s AND (w.user_id=%s OR %s) ORDER BY w.created_at DESC,w.id DESC LIMIT %s''',
            (actor['lab_id'], actor['id'], actor['role'] == 'admin', limit)).fetchall()


def update(actor, order_id, payload, key, request_id):
    fingerprint = digest([str(order_id), payload])
    with connect() as db:
        row = scoped(db, actor, order_id)
        if actor['role'] != 'admin':
            raise HTTPException(403, 'forbidden')
        old = previous(db, actor, 'work_order.status', key, fingerprint)
        if old is not None:
            return old
        db.execute('SELECT id FROM devices WHERE id=%s AND lab_id=%s FOR NO KEY UPDATE', (row['device_id'], actor['lab_id'])).fetchone()
        row = scoped(db, actor, order_id, lock=True)
        if row['version'] != payload['version']:
            raise HTTPException(409, 'work_order_version_conflict')
        status = payload['status']
        if NEXT.get(row['status']) != status:
            raise HTTPException(409, 'invalid_work_order_transition')
        if status == 'resolved' and not (payload['process'] and payload['resolution']):
            raise HTTPException(422, 'resolution_details_required')
        if status == 'closed' and not payload['closing_note']:
            raise HTTPException(422, 'closing_note_required')
        result = db.execute(f'''UPDATE work_orders AS w SET status=%s,version=version+1,
            assignee_id=coalesce(assignee_id,%s) WHERE id=%s RETURNING {FIELDS}''',
            (status, actor['id'], order_id)).fetchone()
        sync_device(db, actor, row['device_id'], request_id)
        detail_fields = {'in_progress': (), 'resolved': ('process', 'resolution'), 'closed': ('closing_note',)}
        audit(db, actor, result, row['status'], {field: payload[field] for field in detail_fields[status]}, request_id)
        reply = jsonable_encoder(result)
        remember(db, actor, 'work_order.status', key, fingerprint, reply)
        return reply
