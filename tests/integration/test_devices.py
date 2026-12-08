from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from backend.app.async_tasks.service import connect
from tests.integration.test_reservation_api import booking, window, draft, consume  # noqa: F401


def test_device_admin_scope_idempotency_and_conflict(booking):  # noqa: F811
    request, device, _, lab = booking
    payload = {'name':'Fictional printer','model':'P-1','location':'Demo room','state':'available'}
    assert request('POST','/devices',who=None,key='anonymous',payload=payload).status_code == 401
    assert request('POST','/devices',key='owner',payload=payload).status_code == 403
    assert request('PUT',f'/devices/{device}',who='foreign',key='foreign',payload={**payload,'version':0}).status_code == 403
    # The foreign user role is not an administrator; use a same-lab admin for missing/foreign resource equivalence.
    assert request('PUT',f'/devices/{uuid4()}',who='admin',key='missing',payload={**payload,'version':0}).status_code == 404
    assert request('POST','/devices',who='admin',key='invalid',payload={**payload,'lab_id':str(uuid4())}).status_code == 422
    created = request('POST','/devices',who='admin',key='create',payload=payload)
    assert created.status_code == 201
    item = created.json()
    new_id = item['device_id']
    try:
        assert item['model']=='P-1' and item['location']=='Demo room' and item['version']==1
        assert request('POST','/devices',who='admin',key='create',payload=payload).json()==item
        assert request('POST','/devices',who='admin',key='create',payload={**payload,'name':'changed'}).status_code==409
        assert request('GET',f'/devices/{new_id}',who='foreign').status_code==404
        update={**payload,'state':'maintenance','version':1}
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies=list(pool.map(lambda key: request('PUT',f'/devices/{new_id}',who='admin',key=key,payload=update),['race1','race2']))
        assert sorted(r.status_code for r in replies)==[200,409]
        current=request('GET',f'/devices/{new_id}').json()
        assert current['state']=='maintenance' and current['available'] is False and current['version']==2
        with connect() as db:
            assert db.execute('SELECT count(*) AS n FROM device_audit WHERE device_id=%s',(new_id,)).fetchone()['n']==2
    finally:
        with connect() as db:
            db.execute('DELETE FROM devices WHERE id=%s AND lab_id=%s',(new_id,lab))


def test_disabling_preserves_bookings_and_schedule_privacy(booking):  # noqa: F811
    request, device, _, lab = booking
    times=window(device)
    item=draft(request,times)
    assert consume(request,item).status_code==200
    result=request('PUT',f'/devices/{device}',who='admin',key='disable',payload={
        'name':'Fictional scope','model':'D-1','location':'Room','state':'disabled','version':0})
    assert result.status_code==200 and result.json()['future_reservations']==1
    assert request('GET','/reservations').json()['items'][0]['status']=='active'
    params=f"?start_at={times['start_at'].replace('+','%2B')}&end_at={times['end_at'].replace('+','%2B')}"
    result=request('GET',f'/devices/{device}/schedule'+params)
    assert result.status_code==200
    row,=result.json()['items']
    assert set(row)=={'start_at','end_at'}
    assert request('GET',f'/devices/{device}/schedule'+params,who='foreign').status_code==404
    assert request('POST','/reservations',key='disabled',payload=times).status_code==409
    with connect() as db:
        assert db.execute('SELECT count(*) AS n FROM reservations WHERE device_id=%s AND status=%s',(device,'active')).fetchone()['n']==1


def test_device_audit_failure_rolls_back(booking):  # noqa: F811
    from psycopg.errors import CheckViolation
    from backend.app.services import device_service
    request, device, _, lab = booking
    with connect() as db:
        actor=db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'",(lab,)).fetchone()
        db.execute("ALTER TABLE device_audit ADD CONSTRAINT device_fixture_failure CHECK(operation<>'update') NOT VALID")
    try:
        with pytest.raises(CheckViolation):
            device_service.write(actor,device,{'name':'must rollback','model':'','location':'','state':'disabled','version':0},'rollback',uuid4())
        assert request('GET',f'/devices/{device}').json()['name']=='Fictional scope'
        assert request('GET',f'/devices/{device}').json()['available'] is True
    finally:
        with connect() as db:
            db.execute('ALTER TABLE device_audit DROP CONSTRAINT device_fixture_failure')
