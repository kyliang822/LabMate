"""Reservation authorization, idempotency, confirmation and atomic writes."""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.errors import ExclusionViolation
from psycopg.types.json import Jsonb

from backend.app.async_tasks.service import connect

logger = logging.getLogger(__name__)
FIELDS = 'r.id AS reservation_id,r.device_id,r.user_id,r.start_at,r.end_at,r.status'


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def previous(db, actor, action, key, fingerprint):
    identity = (actor['lab_id'], actor['id'], action, key)
    db.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 503))',
               (':'.join(map(str, identity)),))
    row = db.execute('''SELECT payload_hash,result FROM reservation_commands
        WHERE lab_id=%s AND user_id=%s AND operation=%s AND idempotency_key=%s''', identity).fetchone()
    if row and row['payload_hash'] != fingerprint:
        raise HTTPException(409, 'idempotency_conflict')
    return row['result'] if row else None


def remember(db, actor, action, key, fingerprint, result):
    db.execute('INSERT INTO reservation_commands VALUES (%s,%s,%s,%s,%s,%s)',
               (actor['lab_id'], actor['id'], action, key, fingerprint, Jsonb(result)))


def credential(db, draft):
    secret = db.execute('SELECT secret FROM reservation_confirmation_key WHERE id=1').fetchone()['secret']
    binding = [str(draft['id']), str(draft['lab_id']), str(draft['user_id']),
               draft['operation'], draft['parameters'], draft['preview'],
               draft['expires_at'].astimezone(timezone.utc).isoformat()]
    return hmac.digest(secret, digest(binding).encode(), 'sha256').hex()


def available_device(db, actor, device_id):
    device = db.execute('SELECT name,available FROM devices WHERE id=%s AND lab_id=%s FOR SHARE',
                        (device_id, actor['lab_id'])).fetchone()
    if not device:
        raise HTTPException(404, 'not_found')
    if not device['available']:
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


def creation_preview(db, actor, parameters):
    name = available_device(db, actor, parameters['device_id'])
    if datetime.fromisoformat(parameters['start_at']) < datetime.now(timezone.utc):
        raise HTTPException(409, 'reservation_already_started')
    return {**parameters, 'device_name': name}


def prepare(actor, operation, parameters, key):
    fingerprint = digest(parameters)
    action = 'draft.' + operation
    with connect() as db:
        old = previous(db, actor, action, key, fingerprint)
        if old is not None:
            reply = old
            draft = db.execute('SELECT * FROM reservation_drafts WHERE id=%s', (old['draft_id'],)).fetchone()
            if not draft or digest(draft['parameters']) != fingerprint or draft['preview'] != old['preview']:
                raise HTTPException(409, 'draft_changed')
        else:
            if operation == 'create':
                preview = creation_preview(db, actor, parameters)
            else:
                preview = jsonable_encoder(cancellable(db, actor, parameters))
                preview['reason'] = parameters['reason']
            draft = db.execute('''INSERT INTO reservation_drafts
                (id,lab_id,user_id,operation,parameters,preview) VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING *''', (uuid4(), actor['lab_id'], actor['id'], operation,
                                 Jsonb(parameters), Jsonb(preview))).fetchone()
            reply = jsonable_encoder({'draft_id': draft['id'], 'operation': operation,
                                       'expires_at': draft['expires_at'], 'preview': preview})
            remember(db, actor, action, key, fingerprint, reply)
        return {**reply, 'confirmation_token': credential(db, draft)}


def apply_draft(db, actor, draft):
    parameters = draft['parameters']
    if draft['operation'] == 'create':
        creation_preview(db, actor, parameters)
        return db.execute(f'''INSERT INTO reservations AS r
            (id,lab_id,device_id,user_id,start_at,end_at) VALUES (%s,%s,%s,%s,%s,%s)
            RETURNING {FIELDS}''',
            (uuid4(), actor['lab_id'], parameters['device_id'], actor['id'],
             parameters['start_at'], parameters['end_at'])).fetchone()
    row = cancellable(db, actor, parameters)
    return db.execute(f"UPDATE reservations AS r SET status='cancelled' WHERE id=%s RETURNING {FIELDS}",
                      (row['reservation_id'],)).fetchone()


def confirm(actor, draft_id, token, key, request_id):
    fingerprint = digest([str(draft_id), token])
    with connect() as db:
        old = previous(db, actor, 'confirm', key, fingerprint)
        if old is not None:
            return old
        draft = db.execute('''SELECT *,expires_at<=clock_timestamp() AS expired FROM reservation_drafts
            WHERE id=%s AND lab_id=%s AND user_id=%s FOR UPDATE''',
            (draft_id, actor['lab_id'], actor['id'])).fetchone()
        if not draft:
            raise HTTPException(404, 'not_found')
        if not hmac.compare_digest(credential(db, draft), token):
            raise HTTPException(403, 'invalid_confirmation')
        if draft['expired'] or draft['consumed_at']:
            raise HTTPException(409, 'draft_expired_or_consumed')
        try:
            row = apply_draft(db, actor, draft)
        except ExclusionViolation as exc:
            if exc.diag.constraint_name != 'reservations_no_overlap':
                raise
            raise HTTPException(409, 'reservation_overlap') from None
        db.execute('UPDATE reservation_drafts SET consumed_at=clock_timestamp() WHERE id=%s', (draft_id,))
        db.execute('''INSERT INTO reservation_audit
            (reservation_id,draft_id,actor_id,lab_id,request_id,operation,reason)
            VALUES (%s,%s,%s,%s,%s,%s,%s)''',
            (row['reservation_id'], draft_id, actor['id'], actor['lab_id'], request_id,
             draft['operation'], draft['parameters'].get('reason')))
        reply = jsonable_encoder(row)
        remember(db, actor, 'confirm', key, fingerprint, reply)
        return reply


def devices(actor, limit):
    with connect() as db:
        return db.execute('''SELECT id AS device_id,name,available FROM devices WHERE lab_id=%s
            ORDER BY name,id LIMIT %s''', (actor['lab_id'], limit)).fetchall()


def list_reservations(actor, limit):
    with connect() as db:
        return db.execute(f'''SELECT {FIELDS},d.name AS device_name
            FROM reservations r JOIN devices d ON d.id=r.device_id
            WHERE r.lab_id=%s AND (r.user_id=%s OR %s)
            ORDER BY r.start_at DESC,r.id DESC LIMIT %s''',
            (actor['lab_id'], actor['id'], actor['role'] == 'admin', limit)).fetchall()
