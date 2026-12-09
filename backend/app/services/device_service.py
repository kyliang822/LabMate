"""Authorized device administration sharing reservation locks and command storage."""
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from backend.app.async_tasks.service import connect
from backend.app.services.action_drafts import digest, previous, remember

FIELDS = """d.id AS device_id,d.name,d.available,coalesce(m.model,'') AS model,
    coalesce(m.location,'') AS location,coalesce(m.version,0) AS version,
    CASE WHEN d.available THEN 'available' ELSE coalesce(m.state,'disabled') END AS state"""


def detail(db, actor, device_id):
    row = db.execute(f'''SELECT {FIELDS} FROM devices d LEFT JOIN device_details m ON m.device_id=d.id
        WHERE d.id=%s AND d.lab_id=%s AND m.deleted_at IS NULL''', (device_id, actor['lab_id'])).fetchone()
    if not row:
        raise HTTPException(404, 'not_found')
    row['future_reservations'] = db.execute('''SELECT count(*) AS n FROM reservations
        WHERE device_id=%s AND lab_id=%s AND status='active' AND end_at>clock_timestamp()''',
        (device_id, actor['lab_id'])).fetchone()['n']
    return row


def get(actor, device_id):
    with connect() as db:
        return detail(db, actor, device_id)


def write(actor, device_id, payload, key, request_id):
    if actor['role'] != 'admin':
        raise HTTPException(403, 'forbidden')
    operation = 'create' if device_id is None else 'update'
    fingerprint = digest([str(device_id), payload])
    command = 'device.' + operation
    with connect() as db:
        # Check scope before looking up the command, including on a replay.
        if device_id is not None:
            if not db.execute('SELECT id FROM devices WHERE id=%s AND lab_id=%s FOR NO KEY UPDATE',
                              (device_id, actor['lab_id'])).fetchone():
                raise HTTPException(404, 'not_found')
        old = previous(db, actor, command, key, fingerprint)
        if old is not None:
            return old
        if device_id is not None:
            detail(db, actor, device_id)
        if device_id is not None and payload['state'] == 'available' and db.execute(
                "SELECT 1 FROM work_orders WHERE device_id=%s AND lab_id=%s AND status IN ('pending','in_progress') LIMIT 1",
                (device_id, actor['lab_id'])).fetchone():
            raise HTTPException(409, 'device_has_unresolved_work_orders')
        if device_id is None:
            device_id = uuid4()
            db.execute('INSERT INTO devices(id,lab_id,name,available) VALUES (%s,%s,%s,%s)',
                       (device_id, actor['lab_id'], payload['name'], payload['state'] == 'available'))
        else:
            current = detail(db, actor, device_id)
            if current['version'] != payload['version']:
                raise HTTPException(409, 'device_version_conflict')
            db.execute('UPDATE devices SET name=%s,available=%s WHERE id=%s AND lab_id=%s',
                       (payload['name'], payload['state'] == 'available', device_id, actor['lab_id']))
        db.execute('''INSERT INTO device_details(device_id,model,location,state) VALUES (%s,%s,%s,%s)
            ON CONFLICT(device_id) DO UPDATE SET model=excluded.model,location=excluded.location,
            state=excluded.state,repair_managed=false,version=device_details.version+1''',
            (device_id,payload['model'],payload['location'],payload['state']))
        result = jsonable_encoder(detail(db, actor, device_id))
        db.execute('''INSERT INTO device_audit(device_id,lab_id,actor_id,request_id,operation,snapshot)
            VALUES (%s,%s,%s,%s,%s,%s)''',
            (device_id,actor['lab_id'],actor['id'],request_id,operation,Jsonb(result)))
        remember(db, actor, command, key, fingerprint, result)
        return result


def delete(actor, device_id, version, key, request_id):
    if actor['role'] != 'admin':
        raise HTTPException(403, 'forbidden')
    with connect() as db:
        if not db.execute('SELECT id FROM devices WHERE id=%s AND lab_id=%s FOR NO KEY UPDATE',
                          (device_id, actor['lab_id'])).fetchone():
            raise HTTPException(404, 'not_found')
        fingerprint=digest([str(device_id), version])
        old=previous(db,actor,'device.delete',key,fingerprint)
        if old is not None:
            return old
        current=detail(db,actor,device_id)
        if current['version']!=version:
            raise HTTPException(409,'device_version_conflict')
        if current['future_reservations']:
            raise HTTPException(409,'device_has_active_reservations')
        if db.execute("SELECT 1 FROM work_orders WHERE device_id=%s AND lab_id=%s AND status<>'closed' LIMIT 1",
                      (device_id,actor['lab_id'])).fetchone():
            raise HTTPException(409,'device_has_open_work_orders')
        db.execute('UPDATE devices SET available=false WHERE id=%s',(device_id,))
        db.execute('''INSERT INTO device_details(device_id,model,location,state,deleted_at)
            VALUES (%s,%s,%s,'disabled',clock_timestamp()) ON CONFLICT(device_id) DO UPDATE
            SET state='disabled',deleted_at=clock_timestamp(),version=device_details.version+1''',
            (device_id,current['model'],current['location']))
        result={'device_id':str(device_id),'status':'deleted'}
        db.execute('''INSERT INTO device_audit(device_id,lab_id,actor_id,request_id,operation,snapshot)
            VALUES (%s,%s,%s,%s,'delete',%s)''',(device_id,actor['lab_id'],actor['id'],request_id,Jsonb(jsonable_encoder(current))))
        remember(db,actor,'device.delete',key,fingerprint,result)
        return result


def schedule(actor, device_id, start, end):
    with connect() as db:
        if not db.execute('SELECT 1 FROM devices WHERE id=%s AND lab_id=%s AND NOT EXISTS (SELECT 1 FROM device_details WHERE device_id=devices.id AND deleted_at IS NOT NULL)',
                          (device_id, actor['lab_id'])).fetchone():
            raise HTTPException(404, 'not_found')
        rows = db.execute('''SELECT start_at,end_at FROM reservations
            WHERE device_id=%s AND lab_id=%s AND status='active'
            AND tstzrange(start_at,end_at,'[)') && tstzrange(%s,%s,'[)')
            ORDER BY start_at LIMIT 501''', (device_id,actor['lab_id'],start,end)).fetchall()
        if len(rows) > 500:
            raise HTTPException(422, 'shorter_time_range_required')
        return {'items': rows}
