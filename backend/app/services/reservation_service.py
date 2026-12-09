"""Reservation authorization, idempotency, confirmation and atomic writes."""
import logging
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.errors import ExclusionViolation

from backend.app.async_tasks.service import connect
from backend.app.services.device_service import FIELDS as DEVICE_FIELDS

logger = logging.getLogger(__name__)
FIELDS = 'r.id AS reservation_id,r.device_id,r.user_id,r.start_at,r.end_at,r.status'


def available_device(db, actor, device_id, *, for_booking=False):
    # Serialize inserts per device before checking the exclusion constraint.
    lock = 'FOR NO KEY UPDATE' if for_booking else 'FOR SHARE'
    device = db.execute('SELECT name,available FROM devices WHERE id=%s AND lab_id=%s AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=devices.id AND deleted_at IS NOT NULL) ' + lock,
                        (device_id, actor['lab_id'])).fetchone()
    if db.execute('SELECT 1 FROM device_details WHERE device_id=%s AND deleted_at IS NOT NULL',
                  (device_id,)).fetchone():
        raise HTTPException(404, 'not_found')
    if not device:
        raise HTTPException(404, 'not_found')
    unresolved = db.execute("SELECT 1 FROM work_orders WHERE device_id=%s AND lab_id=%s AND status IN ('pending','in_progress') LIMIT 1",
                            (device_id, actor['lab_id'])).fetchone()
    if not device['available'] or unresolved:
        raise HTTPException(409, 'device_unavailable')
    return device['name']


def cancellable(db, actor, parameters):
    row = db.execute(f'''SELECT {FIELDS},d.name AS device_name FROM reservations r
        JOIN devices d ON d.id=r.device_id
        WHERE r.id=%s AND r.lab_id=%s AND (r.user_id=%s OR %s) FOR UPDATE OF r''',
        (parameters['reservation_id'], actor['lab_id'], actor['id'], actor['role'] == 'admin')).fetchone()
    if not row:
        raise HTTPException(404, 'not_found')
    if actor['role'] == 'admin' and not parameters['reason']:
        raise HTTPException(422, 'cancellation_reason_required')
    if row['status'] != 'active' or row['start_at'] <= datetime.now(timezone.utc):
        raise HTTPException(409, 'reservation_not_cancellable')
    return row


def creation_preview(db, actor, parameters, *, for_booking=False):
    name = available_device(db, actor, parameters['device_id'], for_booking=for_booking)
    if datetime.fromisoformat(parameters['start_at']) < datetime.now(timezone.utc):
        raise HTTPException(409, 'reservation_already_started')
    return {**parameters, 'device_name': name}


def draft_preview(db, actor, parameters, *, operation):
    if operation == 'create':
        return creation_preview(db, actor, parameters)
    preview = jsonable_encoder(cancellable(db, actor, parameters))
    return {**preview, 'reason': parameters['reason']}


def apply_draft(db, actor, draft, request_id):
    try:
        parameters = draft['parameters']
        if draft['operation'] == 'create':
            creation_preview(db, actor, parameters, for_booking=True)
            row = db.execute(f'''INSERT INTO reservations AS r
                (id,lab_id,device_id,user_id,start_at,end_at) VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING {FIELDS}''',
                (uuid4(), actor['lab_id'], parameters['device_id'], actor['id'],
                 parameters['start_at'], parameters['end_at'])).fetchone()
        else:
            row = cancellable(db, actor, parameters)
            row = db.execute(f"UPDATE reservations AS r SET status='cancelled' WHERE id=%s RETURNING {FIELDS}",
                              (row['reservation_id'],)).fetchone()
    except ExclusionViolation as exc:
        if exc.diag.constraint_name != 'reservations_no_overlap':
            raise
        raise HTTPException(409, 'reservation_overlap') from None
    db.execute('''INSERT INTO reservation_audit
        (reservation_id,draft_id,actor_id,lab_id,request_id,operation,reason)
        VALUES (%s,%s,%s,%s,%s,%s,%s)''',
        (row['reservation_id'], draft['id'], actor['id'], actor['lab_id'], request_id,
         draft['operation'], draft['parameters'].get('reason')))
    return row


def devices(actor, limit, name=None, available=None):
    with connect() as db:
        return db.execute(f'''SELECT {DEVICE_FIELDS} FROM devices d LEFT JOIN device_details m ON m.device_id=d.id WHERE d.lab_id=%s AND m.deleted_at IS NULL
            AND (%s::text IS NULL OR strpos(lower(d.name), lower(%s))>0)
            AND (%s::boolean IS NULL OR available=%s)
            ORDER BY d.name,d.id LIMIT %s''', (actor['lab_id'], name, name, available, available, limit)).fetchall()


def availability(actor, device_id, start_at, end_at):
    with connect() as db:
        row = db.execute('''SELECT d.available AND NOT EXISTS (
                SELECT 1 FROM work_orders w WHERE w.device_id=d.id AND w.lab_id=d.lab_id
                AND w.status IN ('pending','in_progress')
            ) AND NOT EXISTS (
                SELECT 1 FROM reservations r WHERE r.device_id=d.id AND r.status='active'
                AND tstzrange(r.start_at,r.end_at,'[)') && tstzrange(%s,%s,'[)')
            ) AS available FROM devices d WHERE d.id=%s AND d.lab_id=%s
            AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=d.id AND deleted_at IS NOT NULL)''',
                         (start_at,end_at,device_id,actor['lab_id'])).fetchone()
        if not row:
            raise HTTPException(404, 'not_found')
        return {'device_id': device_id, 'start_at': start_at, 'end_at': end_at, **row}


def list_reservations(actor, limit, *, alerts=False):
    with connect() as db:
        return db.execute(f"""WITH scoped AS (
            SELECT {FIELDS},d.name AS device_name,
                (NOT d.available OR EXISTS (
                    SELECT 1 FROM work_orders w WHERE w.device_id=r.device_id AND w.lab_id=r.lab_id
                    AND w.status IN ('pending','in_progress')
                )) AS device_affected
            FROM reservations r JOIN devices d ON d.id=r.device_id
            WHERE r.lab_id=%s AND (r.user_id=%s OR %s)
        ), labelled AS (
            SELECT *, CASE WHEN status='cancelled' THEN 'cancelled'
                WHEN end_at<=now() THEN 'ended'
                WHEN device_affected THEN 'affected' ELSE 'active' END AS display_status
            FROM scoped
        ) SELECT * FROM labelled WHERE (NOT %s OR display_status='affected')
        ORDER BY start_at DESC,reservation_id DESC LIMIT %s""",
            (actor['lab_id'], actor['id'], actor['role'] == 'admin' and not alerts, alerts, limit)).fetchall()
