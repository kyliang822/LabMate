"""Management regression tests with real PostgreSQL; never use the daily DB."""
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation

from backend.app.async_tasks.service import connect
from backend.app.main import app
from backend.app.services import device_service
from tests.integration.test_async_foundation import setup  # noqa: F401
from tests.integration.test_reservation_api import booking, window, draft, consume  # noqa: F401
from tests.integration.test_work_orders import repair, ticket, patch  # noqa: F401
from tests.integration.test_managed_engineering import source
from worker import tasks


def test_device_delete_scope_replay_and_hidden_entrypoints(booking):  # noqa: F811
    request,device,_,lab=booking
    path=f'/devices/{device}?version=0'
    assert request('DELETE',path,who=None,key='none').status_code==401
    assert request('DELETE',path,key='owner').status_code==403
    assert request('DELETE',f'/devices/{uuid4()}?version=0',who='admin',key='missing').status_code==404
    assert request('DELETE',f'/devices/{device}?version=4',who='admin',key='stale').status_code==409
    result=request('DELETE',path,who='admin',key='delete')
    assert result.status_code==200 and result.json()=={'device_id':str(device),'status':'deleted'}
    assert request('DELETE',path,who='admin',key='delete').json()==result.json()
    assert request('DELETE',f'/devices/{device}?version=1',who='admin',key='delete').status_code==409
    assert request('GET',f'/devices/{device}').status_code==404
    assert all(d['device_id']!=str(device) for d in request('GET','/devices').json()['items'])
    assert request('POST','/reservations',key='new',payload=window(device)).status_code==404
    assert request('POST','/work-orders',key='repair',payload={'device_id':str(device),'symptom':'No picture','troubleshooting':'None'}).status_code==404
    assert request('PUT',f'/devices/{device}',who='admin',key='restore',payload={'name':'must not restore','version':1}).status_code==404
    with connect() as db:
        assert db.execute('SELECT available FROM devices WHERE id=%s',(device,)).fetchone()['available'] is False
        assert db.execute('SELECT deleted_at FROM device_details WHERE device_id=%s',(device,)).fetchone()['deleted_at'] is not None
        assert db.execute("SELECT count(*) AS n FROM device_audit WHERE device_id=%s AND operation='delete'",(device,)).fetchone()['n']==1
        assert db.execute('SELECT count(*) AS n FROM reservations WHERE lab_id=%s',(lab,)).fetchone()['n']==0
        actor=db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'",(lab,)).fetchone()
        token='admin-delete-scope-'+uuid4().hex
        import hashlib
        db.execute("INSERT INTO access_tokens VALUES (%s,%s,now()+interval '1 hour')",(hashlib.sha256(token.encode()).hexdigest(),actor['id']))
    with TestClient(app) as client:
        response=client.post('/api/v1/materials',headers={'Authorization':'Bearer '+token,'Idempotency-Key':'deleted-upload'},data={'device_id':str(device)},files={'file':('demo.txt',b'demo','text/plain')})
        assert response.status_code==404


def test_device_delete_association_block_and_history(repair):  # noqa: F811
    request,device,_,_=repair
    booking_result=consume(request,draft(request,window(device))).json()
    path=f'/devices/{device}?version=0'
    blocked=request('DELETE',path,who='admin',key='has-booking')
    assert blocked.status_code==409 and blocked.json()['code']=='device_has_active_reservations'
    with connect() as db:
        db.execute("UPDATE reservations SET status='cancelled' WHERE id=%s",(booking_result['reservation_id'],))
    order=ticket(request,device)
    path=f"/devices/{device}?version={request('GET',f'/devices/{device}').json()['version']}"
    blocked=request('DELETE',path,who='admin',key='has-order')
    assert blocked.status_code==409 and blocked.json()['code']=='device_has_open_work_orders'
    assert patch(request,order,1,'in_progress').status_code==200
    assert patch(request,order,2,'resolved',process='fixture',resolution='fixture resolved').status_code==200
    assert patch(request,order,3,'closed',closing_note='fixture verified').status_code==200
    path=f"/devices/{device}?version={request('GET',f'/devices/{device}').json()['version']}"
    assert request('DELETE',path,who='admin',key='after-close').status_code==200
    assert request('GET',order).json()['status']=='closed'
    assert request('GET','/reservations').json()['items'][0]['reservation_id']==booking_result['reservation_id']


def test_device_delete_audit_failure_rolls_back(booking):  # noqa: F811
    request,device,_,lab=booking
    with connect() as db:
        actor=db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'",(lab,)).fetchone()
        db.execute("ALTER TABLE device_audit ADD CONSTRAINT delete_fixture_failure CHECK(operation<>'delete') NOT VALID")
    try:
        with pytest.raises(CheckViolation):
            device_service.delete(actor,device,0,'rollback',uuid4())
        assert request('GET',f'/devices/{device}').json()['available'] is True
        with connect() as db:
            assert not db.execute('SELECT 1 FROM device_details WHERE device_id=%s AND deleted_at IS NOT NULL',(device,)).fetchone()
    finally:
        with connect() as db:
            db.execute('ALTER TABLE device_audit DROP CONSTRAINT delete_fixture_failure')


def test_delete_races_booking_confirmation_without_orphaned_booking(booking):  # noqa: F811
    request,device,_,lab=booking
    prepared=draft(request,window(device))
    barrier=Barrier(2)
    def run(kind):
        barrier.wait(timeout=5)
        if kind=='delete':
            return request('DELETE',f'/devices/{device}?version=0',who='admin',key='race-delete')
        return consume(request,prepared)
    with ThreadPoolExecutor(max_workers=2) as pool:
        deleted,confirmed=list(pool.map(run,['delete','confirm']))
    with connect() as db:
        active=db.execute("SELECT count(*) AS n FROM reservations WHERE lab_id=%s AND status='active'",(lab,)).fetchone()['n']
        tombstone=db.execute('SELECT 1 FROM device_details WHERE device_id=%s AND deleted_at IS NOT NULL',(device,)).fetchone()
        if confirmed.status_code==200:
            assert deleted.status_code==409 and active==1 and not tombstone
        else:
            assert deleted.status_code==200 and confirmed.status_code==404 and active==0 and tombstone


def test_material_catalog_pending_ready_and_two_agent_bindings(setup,monkeypatch):  # noqa: F811
    tokens,_,_,users=setup
    headers={'Authorization':'Bearer '+tokens[0],'Idempotency-Key':'named-upload'}
    with TestClient(app) as client:
        reply=client.post('/api/v1/materials',headers=headers,files={'file':('../投影仪指导.txt','就绪标记为蓝色圆点。'.encode(),'text/plain')})
        assert reply.status_code==202
        task=reply.json()['task_id']
        m,=client.get('/api/v1/materials',headers=headers).json()['items']
        assert m['name']=='投影仪指导.txt' and m['status']=='queued' and m['ready'] is False
        assert 'storage_key' not in m
        assert client.get('/api/v1/materials',headers={'Authorization':'Bearer '+tokens[1]}).json()['items']==[]
        monkeypatch.setattr(tasks,'embed_chunks',lambda chunks:('fixture',2,[[1.,0.] for _ in chunks]))
        assert tasks.process_material(task)=='ready'
        m,=client.get('/api/v1/materials',headers=headers).json()['items']
        assert m['ready'] is True and '蓝色圆点' in m['preview']
        def post(path,body,method='POST'):
            return client.request(method,'/api/v1'+path,headers={**headers,'Idempotency-Key':uuid4().hex},json=body)
        s=post('/skills',{'source':source()}).json()
        agent1=post('/agents',{'name':'One','skill_ids':[s['id']],'material_ids':[m['material_id']]}).json()
        agent2=post('/agents',{'name':'Two'}).json()
        def detail(a):return client.get('/api/v1/agents/'+a['id'],headers=headers).json()
        assert detail(agent2)['skill_ids']==[] and detail(agent2)['material_ids']==[]
        post('/skills',{'source':source().replace('就绪指导','独立技能')})
        assert detail(agent2)['skill_ids']==[] and detail(agent1)['skill_ids']==[s['id']]
        assert post('/agents/'+agent1['id'],{'name':'One','version':1,'skill_ids':[],'material_ids':[]},'PUT').status_code==200
        assert detail(agent1)['skill_ids']==[] and detail(agent1)['material_ids']==[]
        assert post('/agents/'+agent2['id'],{'name':'Two','version':1,'skill_ids':[s['id']],'material_ids':[m['material_id']]},'PUT').status_code==200
        assert detail(agent1)['skill_ids']==[] and detail(agent2)['skill_ids']==[s['id']]
