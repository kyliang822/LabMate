from uuid import uuid4

from backend.app import assistant_api
from backend.app.schemas.reservation import ReservationInput
from backend.app.async_tasks.service import connect
from tests.integration.test_mcp_t11 import endpoint, terms  # noqa: F401
from tests.integration.test_reservation_api import booking  # noqa: F401
from tests.integration.test_work_orders import repair  # noqa: F401


def test_assistant_uses_real_mcp_with_trusted_confirmation(endpoint, repair, monkeypatch):  # noqa: F811
    request, device, _, lab = repair
    monkeypatch.setenv('MCP_BASE_URL',endpoint[0])
    monkeypatch.setenv('LABMATE_MCP_SERVICE_KEY',endpoint[1])
    values=terms(device)

    async def extract(payload):
        return ReservationInput(**values)

    monkeypatch.setattr(assistant_api,'extract',extract)
    body={'operation':'reservation','device_id':str(device),'text':'虚构预约请求'}
    reply=request('POST','/assistant/drafts',key='assistant-create',payload=body)
    assert reply.status_code==200,reply.text
    draft=reply.json()['draft']
    assert request('GET','/reservations').json()['items']==[]
    path='/assistant/drafts/'+draft['draft_id']+'/confirm'
    assert request('POST',path,key='confirm',payload={'confirmation_token':'0'*64}).status_code==403
    assert request('POST',path,who='foreign',key='confirm',payload={'confirmation_token':draft['confirmation_token']}).status_code==404
    result=request('POST',path,key='confirm',payload={'confirmation_token':draft['confirmation_token']})
    assert result.status_code==200,result.text
    assert result.json()['device_id']==str(device)
    replay=request('POST',path,key='confirm',payload={'confirmation_token':draft['confirmation_token']})
    assert replay.json()==result.json()
    assert request('POST',path,key='different',payload={'confirmation_token':draft['confirmation_token']}).status_code==409
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM reservations WHERE lab_id=%s AND status='active'",(lab,)).fetchone()['n']==1
        assert db.execute('SELECT count(*) AS n FROM reservation_audit WHERE lab_id=%s',(lab,)).fetchone()['n']==1


def test_configured_but_unavailable_mcp_is_not_silent_fallback(repair, monkeypatch):  # noqa: F811
    request, device, _, lab = repair
    monkeypatch.setenv('MCP_BASE_URL','http://127.0.0.1:1/mcp')
    monkeypatch.setenv('LABMATE_MCP_SERVICE_KEY','x'*32)

    async def extract(payload):
        return ReservationInput(**terms(device))

    monkeypatch.setattr(assistant_api,'extract',extract)
    reply=request('POST','/assistant/drafts',key=uuid4().hex,payload={
        'operation':'reservation','device_id':str(device),'text':'虚构预约'})
    assert reply.status_code==503 and reply.json()['code']=='mcp_unavailable'
    with connect() as db:
        assert db.execute('SELECT count(*) AS n FROM reservation_drafts WHERE lab_id=%s',(lab,)).fetchone()['n']==0
        assert db.execute('SELECT count(*) AS n FROM reservations WHERE lab_id=%s',(lab,)).fetchone()['n']==0


def test_tool_claiming_success_without_committed_command_is_rejected(repair,monkeypatch):  # noqa: F811
    from ai_service.agent import mcp_client
    request,device,_,lab=repair
    draft=request('POST','/reservations',key='claimed-draft',payload=terms(device)).json()
    monkeypatch.setenv('MCP_BASE_URL','http://127.0.0.1:1/mcp')

    async def fake_success(*args):
        return {'reservation_id':str(uuid4()),'status':'active'}

    monkeypatch.setattr(mcp_client,'call',fake_success)
    response=request('POST','/assistant/drafts/'+draft['draft_id']+'/confirm',key='claim',
                     payload={'confirmation_token':draft['confirmation_token']})
    assert response.status_code==503 and response.json()['code']=='unverified_tool_result'
    assert request('GET','/reservations').json()['items']==[]
    with connect() as db:
        assert db.execute('SELECT consumed_at FROM reservation_drafts WHERE id=%s',(draft['draft_id'],)).fetchone()['consumed_at'] is None
