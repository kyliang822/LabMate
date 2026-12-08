"""Shared confirmation and idempotency transaction for protected action drafts."""
import hashlib
import hmac
import json
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from backend.app.async_tasks.service import connect
from datetime import timezone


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


def credential(db, draft, *, mcp=False):
    secret = db.execute('SELECT secret FROM reservation_confirmation_key WHERE id=1').fetchone()['secret']
    binding = [str(draft['id']), str(draft['lab_id']), str(draft['user_id']),
               draft['operation'], draft['parameters'], draft['preview'],
               draft['expires_at'].astimezone(timezone.utc).isoformat()]
    domain = b'labmate-mcp-approval-v1:' if mcp else b''
    return hmac.digest(secret, domain + digest(binding).encode(), 'sha256').hex()


def approve_mcp(actor, draft_id, preview_token, replay=False):
    with connect() as db:
        draft = db.execute('''SELECT *,expires_at<=clock_timestamp() AS expired FROM reservation_drafts
            WHERE id=%s AND lab_id=%s AND user_id=%s''',
            (draft_id, actor['lab_id'], actor['id'])).fetchone()
        if not draft:
            raise HTTPException(404, 'not_found')
        if not hmac.compare_digest(credential(db, draft), preview_token):
            raise HTTPException(403, 'invalid_confirmation')
        if (draft['expired'] or draft['consumed_at']) and not (replay and draft['consumed_at']):
            raise HTTPException(409, 'draft_expired_or_consumed')
        return {'approval': credential(db, draft, mcp=True), 'expires_at': draft['expires_at']}


def prepare(actor, operation, parameters, key, preview_for):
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
            preview = preview_for(db, actor, parameters)
            draft = db.execute('''INSERT INTO reservation_drafts
                (id,lab_id,user_id,operation,parameters,preview) VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING *''', (uuid4(), actor['lab_id'], actor['id'], operation,
                                 Jsonb(parameters), Jsonb(preview))).fetchone()
            reply = jsonable_encoder({'draft_id': draft['id'], 'operation': operation,
                                       'expires_at': draft['expires_at'], 'preview': preview})
            remember(db, actor, action, key, fingerprint, reply)
        return {**reply, 'confirmation_token': credential(db, draft)}


def confirm(actor, draft_id, token, key, request_id, handlers, *, mcp=False):
    fingerprint = digest([str(draft_id), token])
    with connect() as db:
        if mcp:
            bound = db.execute('''SELECT * FROM reservation_drafts WHERE id=%s AND lab_id=%s AND user_id=%s''',
                               (draft_id, actor['lab_id'], actor['id'])).fetchone()
            if not bound:
                raise HTTPException(404, 'not_found')
            if bound['operation'] not in handlers:
                raise HTTPException(409, 'draft_operation_mismatch')
            if not hmac.compare_digest(credential(db, bound, mcp=True), token):
                raise HTTPException(403, 'invalid_confirmation')
            fingerprint = digest([str(draft_id), credential(db, bound)])
        old = previous(db, actor, 'confirm', key, fingerprint)
        if old is not None:
            return old
        draft = db.execute('''SELECT *,expires_at<=clock_timestamp() AS expired FROM reservation_drafts
            WHERE id=%s AND lab_id=%s AND user_id=%s FOR UPDATE''',
            (draft_id, actor['lab_id'], actor['id'])).fetchone()
        if not draft:
            raise HTTPException(404, 'not_found')
        if not hmac.compare_digest(credential(db, draft, mcp=mcp), token):
            raise HTTPException(403, 'invalid_confirmation')
        if draft['expired'] or draft['consumed_at']:
            raise HTTPException(409, 'draft_expired_or_consumed')
        row = handlers[draft['operation']](db, actor, draft, request_id)
        db.execute('UPDATE reservation_drafts SET consumed_at=clock_timestamp() WHERE id=%s', (draft_id,))
        reply = jsonable_encoder(row)
        remember(db, actor, 'confirm', key, fingerprint, reply)
        return reply
