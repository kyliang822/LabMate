from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import qa_provider
from backend.app.async_tasks.service import connect,submit
from backend.app.main import app
from tests.integration.test_reservation_api import booking  # noqa: F401
from worker import tasks
from tests.integration.test_mcp_t11 import endpoint  # noqa: F401


def source(enabled='是',tools=''):
    return f'名称：就绪指导\n适用条件：calibration,就绪\n启用：{enabled}\n工具：{tools}\n\n用授权资料解释就绪标记，附出处。'


def test_agent_binding_stream_and_live_skill_toggle(booking,monkeypatch):  # noqa: F811
    request,device,owner,lab=booking
    with connect() as db:
        actor=db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'",(lab,)).fetchone()
    monkeypatch.setattr(tasks,'embed_chunks',lambda chunks: ('fixture',2,[[1.,0.] for _ in chunks]))
    task=submit(actor,device,uuid4().hex,b'calibration blue readiness indicator.', '.txt',uuid4())
    assert tasks.process_material(task)=='ready'
    with connect() as db:
        material=db.execute('SELECT material_id FROM searchable_chunks WHERE lab_id=%s',(lab,)).fetchone()['material_id']
    try:
        assert request('POST','/agents',key=uuid4().hex,payload={'name':'bad'}).status_code==403
        skill=request('POST','/skills',who='admin',key=uuid4().hex,payload={'source':source()}).json()
        body={'name':'Guide','role_prompt':'Explain sources','skill_ids':[skill['id']],'material_ids':[str(material)]}
        agent=request('POST','/agents',who='admin',key=uuid4().hex,payload=body).json()
        assert request('GET','/agents/'+agent['id'],who='foreign').status_code==404
        assert request('POST','/agents',who='admin',key=uuid4().hex,payload=body).status_code==409
        assert request('POST','/agents',who='admin',key=uuid4().hex,payload={**body,'name':'cross','material_ids':[str(uuid4())]}).status_code==404
        conversation=request('POST','/conversations',key=uuid4().hex,payload={'agent_id':agent['id']}).json()
        seen=[]

        async def embedding(question):
            return None

        async def stream(messages,tools):
            seen.append(messages)
            yield {'content':'蓝色指示灯表示就绪[1]。'}
            yield {'content':'请核对型号。'}

        monkeypatch.setattr(qa_provider,'embedding',embedding)
        monkeypatch.setattr(qa_provider,'stream_chat',stream)
        path='/conversations/'+conversation['conversation_id']+'/messages'
        reply=request('POST',path,payload={'question':'calibration','device_id':str(device),'agent_id':str(uuid4())})
        assert reply.status_code==200 and 'event: meta' in reply.text
        assert reply.text.count('event: delta')==2
        assert '就绪指导' in reply.text
        assert '用授权资料解释' in seen[0][0]['content']
        skill_update=request('PUT','/skills/'+skill['id'],who='admin',key=uuid4().hex,payload={'version':1,'source':source('否')})
        assert skill_update.status_code==200
        reply=request('POST',path,payload={'question':'calibration','device_id':str(device)})
        assert '"skill_id":null' in reply.text
        assert '用授权资料解释' not in seen[-1][0]['content']
        assert sum(m['role'] in {'user','assistant'} for m in seen[-1])<=7
        disabled=request('PUT','/agents/'+agent['id'],who='admin',key=uuid4().hex,payload={**body,'version':1,'enabled':False})
        assert disabled.status_code==200
        assert request('POST','/conversations',key=uuid4().hex,payload={'agent_id':agent['id']}).status_code==404
        assert 'event: delta' in request('POST',path,payload={'question':'calibration','device_id':str(device)}).text
        history=request('GET',path).json()['items']
        assert len(history)==3 and all(t['status']=='answered' for t in history)
        assert request('GET','/audit?limit=100').json()['items']

        async def revoked(messages,tools):
            yield {'content':'第一段有依据[1]。'}
            with connect() as db:
                db.execute('DELETE FROM agent_materials WHERE agent_id=%s',(agent['id'],))
            yield {'content':'这段不应继续发出[1]。'}

        monkeypatch.setattr(qa_provider,'stream_chat',revoked)
        response=request('POST',path,payload={'question':'calibration','device_id':str(device)})
        assert '第一段有依据' in response.text and '这段不应继续发出' not in response.text
        assert '"status":"error"' in response.text

    finally:
        with connect() as db:
            db.execute('UPDATE materials SET device_id=NULL WHERE device_id=%s',(device,))
            db.execute('UPDATE material_versions SET device_id=NULL WHERE device_id=%s',(device,))


def test_skill_parser_conflicts_and_tool_policy(booking):  # noqa: F811
    request,_,_,_=booking
    assert request('POST','/skills',who='admin',key=uuid4().hex,payload={'source':source()+'\n'}).status_code==201
    for text in [source().replace('启用：是','启用：是\n启用：否'),source().replace('名称：就绪指导',''),
                 source(tools='create_reservation@server'),source(tools='query_devices@missing')]:
        assert request('POST','/skills',who='admin',key=uuid4().hex,payload={'source':text}).status_code==422
    assert request('POST','/mcp/servers',who='admin',key=uuid4().hex,payload={'name':'bad','url':'http://example.com/mcp'}).status_code==422
    assert request('POST','/mcp/servers',who='admin',key=uuid4().hex,payload={'name':'bad','url':'http://localhost/mcp','secret_env':'QA_MODEL_API_KEY'}).status_code==422


def test_sql_csrf_and_uniform_rejections(booking):  # noqa: F811
    request,device,_,_=booking
    response=request('GET','/search?q=%27%20OR%201%3D1--')
    assert response.status_code==200 and response.json()['items']==[]
    with TestClient(app) as client:
        response=client.post('/api/v1/devices',headers={'Origin':'https://attacker.invalid'},json={'name':'forged'})
        assert response.status_code==401
        response=client.options('/api/v1/devices',headers={'Origin':'https://attacker.invalid',
            'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'})
        assert 'access-control-allow-origin' not in response.headers
    assert request('GET','/devices/'+str(device),who='foreign').json()['code']=='not_found'
    assert request('GET','/devices/'+str(uuid4()),who='foreign').json()['code']=='not_found'
    assert all(d['name']!='forged' for d in request('GET','/devices').json()['items'])


def test_registered_discovery_two_round_loop_limits_disconnect(booking,endpoint,monkeypatch):  # noqa: F811
    from backend.app import managed_answer
    from tests.integration.test_mcp_t11 import terms
    request,device,_,lab=booking
    monkeypatch.setenv('LABMATE_MCP_SERVICE_KEY',endpoint[1])
    server=request('POST','/mcp/servers',who='admin',key=uuid4().hex,payload={'name':'tools','url':endpoint[0]}).json()
    for _ in range(2):
        reply=request('POST','/mcp/servers/'+server['id']+'/connect',who='admin')
        assert reply.json()['status']=='connected'
    info=request('GET','/mcp/servers/'+server['id'],who='admin').json()
    assert len(info['tools'])==6 and 'secret_env' not in info and info['has_token'] is True
    assert endpoint[1] not in str(info)
    skill=request('POST','/skills',who='admin',key=uuid4().hex,payload={'source':source(tools='query_devices@tools,query_availability@tools')}).json()
    agent=request('POST','/agents',who='admin',key=uuid4().hex,payload={'name':'Tool Agent','skill_ids':[skill['id']]}).json()
    c=request('POST','/conversations',key=uuid4().hex,payload={'agent_id':agent['id']}).json()['conversation_id']
    seen=[]

    async def embedding(question):
        return None

    async def stream(messages,tools):
        seen.append(messages)
        yield {'usage':{'prompt_tokens':4,'completion_tokens':1,'total_tokens':5}}
        yield {'usage':{'prompt_tokens':4,'completion_tokens':2,'total_tokens':6}}
        tool_results=[m for m in messages if m['role']=='tool']
        if not tool_results:
            yield {'tool_calls':[{'index':0,'function':{'name':'t0','arguments':'{"limit":10}'}}]}
        elif len(tool_results)==1:
            import json
            yield {'tool_calls':[{'index':0,'function':{'name':'t1','arguments':json.dumps(terms(device))}}]}
        else:
            assert tool_results[0]['content'] and '"number": 1' in tool_results[0]['content']
            yield {'content':'已核对设备[1]与当前空闲状态[2]，实际预约仍需核对草稿并确认。'}

    monkeypatch.setattr(qa_provider,'embedding',embedding)
    monkeypatch.setattr(qa_provider,'stream_chat',stream)
    path='/conversations/'+c+'/messages'
    reply=request('POST',path,payload={'question':'calibration availability','device_id':str(device)})
    assert '"phase":"start"' in reply.text and 'event: delta' in reply.text
    assert reply.text.index('event: tool')<reply.text.index('event: delta')
    assert len(seen)==3
    assert '"evidence_state":"tool_only"' in reply.text and '"status":"answered"' in reply.text
    saved=request('GET',path).json()['items'][0]
    assert [r['name'] for r in saved['citations']]==['query_devices','query_availability']
    assert [r['number'] for r in saved['citations']]==[1,2]
    assert all(r['source_type']=='tool' and 'original_path' not in r for r in saved['citations'])
    assert saved['citations'][1]['data']['device_id']==str(device)
    with connect() as db:
        rows=db.execute("SELECT round,result FROM engineering_audit WHERE lab_id=%s AND action='mcp.call' ORDER BY occurred_at",(lab,)).fetchall()
        assert [(r['round'],r['result']) for r in rows]==[(1,'success'),(2,'success')]
        usage=db.execute("SELECT usage FROM engineering_audit WHERE lab_id=%s AND action='agent.answer' ORDER BY occurred_at DESC LIMIT 1",(lab,)).fetchone()['usage']
        assert usage['model_calls']==3
        assert (usage['prompt_tokens'],usage['completion_tokens'],usage['total_tokens'])==(12,6,18)
        assert db.execute('SELECT count(*) AS n FROM reservations WHERE lab_id=%s',(lab,)).fetchone()['n']==0

    async def bad_citation(messages,tools):
        if messages[-1]['role']!='tool':
            yield {'tool_calls':[{'index':0,'function':{'name':'t0','arguments':'{}'}}]}
        else:
            yield {'content':'不存在的工具出处[99]。'}
    monkeypatch.setattr(qa_provider,'stream_chat',bad_citation)
    bad=request('POST',path,payload={'question':'calibration','device_id':str(device)})
    assert '"reason":"invalid_citation"' in bad.text and '不存在的工具出处' not in bad.text
    assert request('GET',path).json()['items'][0]['status']=='error'

    async def unavailable(messages,tools):
        if messages[-1]['role']=='tool':
            raise qa_provider.ModelFailure('model_http_error',http_status=400)
        yield {'tool_calls':[{'index':0,'function':{'name':'t0','arguments':'{}'}}]}
    monkeypatch.setattr(qa_provider,'stream_chat',unavailable)
    failed=request('POST',path,payload={'question':'calibration','device_id':str(device)})
    assert '"phase":"end"' in failed.text and '"reason":"model_http_error"' in failed.text
    with connect() as db:
        error=db.execute("SELECT usage FROM engineering_audit WHERE lab_id=%s AND action='agent.answer' ORDER BY occurred_at DESC LIMIT 1",(lab,)).fetchone()['usage']
        assert error['failure_stage']=='model_round_2' and error['provider_http_status']==400
    monkeypatch.setattr(qa_provider,'stream_chat',stream)
    monkeypatch.setattr(managed_answer,'MAX_ROUNDS',1)
    reply=request('POST',path,payload={'question':'calibration availability','device_id':str(device)})
    assert '达到上限' in reply.text
    request('POST','/mcp/servers/'+server['id']+'/disconnect',who='admin')
    assert request('GET','/mcp/servers/'+server['id'],who='admin').json()['tools']==[]
    reply=request('POST',path,payload={'question':'calibration','device_id':str(device)})
    assert '"status":"denied"' in reply.text and 'event: delta' in reply.text
    assert request('GET','/mcp/servers/'+server['id'],who='foreign').status_code==403


def test_unapproved_loopback_endpoint_rejected(booking):  # noqa: F811
    request,_,_,_=booking
    response=request('POST','/mcp/servers',who='admin',key=uuid4().hex,payload={
        'name':'unapproved-local-port','url':'http://127.0.0.1:1/mcp'})
    assert response.status_code==422
    assert all(s['name']!='unapproved-local-port' for s in request('GET','/mcp/servers',who='admin').json()['items'])
