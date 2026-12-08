"""Explicit, paid, isolated two-round MCP diagnostic; not in routine test discovery.
Run with LABMATE_LIVE_MCP=1 DATABASE_URL=<independent_test_db>
MCP_LIVE_OUTPUT_DIR=<unused_directory> python -m pytest -q tests/support/mcp_live_diagnostic.py
"""
import json
import os
from pathlib import Path
from uuid import uuid4
from dotenv import load_dotenv
from backend.app import qa_provider
from backend.app.async_tasks.service import connect
from tests.integration.test_async_foundation import setup  # noqa
from tests.integration.test_reservation_api import booking  # noqa
from tests.integration.test_mcp_t11 import endpoint  # noqa
from tests.integration.test_managed_engineering import source


import pytest

@pytest.fixture(scope='module',autouse=True)
def validate_live_environment():
    # This runs before module MCP and function database fixtures can write.
    assert os.getenv('LABMATE_LIVE_MCP')=='1', 'Explicit live opt-in required'
    assert os.environ.get('MCP_LIVE_OUTPUT_DIR'), 'Evidence directory required'
    with connect() as db:
        assert '_test' in db.execute('SELECT current_database() AS name').fetchone()['name'], 'Independent test database required'

@pytest.mark.parametrize('round_number',[1,2])
def test_live_readonly(booking,endpoint,monkeypatch,round_number):  # noqa: F811
    assert os.getenv('LABMATE_LIVE_MCP')=='1', 'Explicit live opt-in required'
    with connect() as db:
        assert '_test' in db.execute('SELECT current_database() AS name').fetchone()['name'], 'Independent test database required'
    output=Path(os.environ['MCP_LIVE_OUTPUT_DIR'])/f'round-{round_number}.json'
    assert not output.exists(), 'Evidence path must be unused'
    output.parent.mkdir(parents=True,exist_ok=True)
    load_dotenv('.env',override=False)
    request,device,_,lab=booking
    monkeypatch.setenv('LABMATE_MCP_SERVICE_KEY',endpoint[1])
    s=request('POST','/mcp/servers',who='admin',key=uuid4().hex,payload={'name':'tools','url':endpoint[0]}).json()
    assert request('POST','/mcp/servers/'+s['id']+'/connect',who='admin').json()['status']=='connected'
    skill=request('POST','/skills',who='admin',key=uuid4().hex,payload={'source':source(tools='query_devices@tools,query_availability@tools').replace('calibration,就绪','空闲,预约,设备')}).json()
    agent=request('POST','/agents',who='admin',key=uuid4().hex,payload={'name':'live diagnostic','role_prompt':'先使用工具查询设备，再检查给定时段空闲情况。只查询，不创建预约。','skill_ids':[skill['id']]}).json()
    c=request('POST','/conversations',key=uuid4().hex,payload={'agent_id':agent['id']}).json()['conversation_id']
    calls=[]
    original=qa_provider.stream_chat
    async def stream(messages,tools):
        if len(calls)>=3:
            raise AssertionError('diagnostic provider call budget exceeded')
        calls.append({'tool_messages':sum(m['role']=='tool' for m in messages),'declared_tools':len(tools)})
        async for delta in original(messages,tools):
            yield delta
    async def embedding(question):return None
    monkeypatch.setattr(qa_provider,'stream_chat',stream)
    monkeypatch.setattr(qa_provider,'embedding',embedding)
    r=request('POST','/conversations/'+c+'/messages',payload={'question':'请先查询并核对当前选择的设备 Fictional scope，再检查北京时间2026年12月15日10:00到11:00是否空闲。只查询，不创建预约。','device_id':str(device)})
    events=[]
    for part in r.text.split('\n\n'):
        if not part.startswith('event:'):
            continue
        event,data=part.split('\n',1)
        data=json.loads(data.removeprefix('data: '))
        if event in {'event: tool','event: done','event: error'}:
            events.append({'event':event,'data':data})
    with connect() as db:
        audit=db.execute("SELECT usage,result FROM engineering_audit WHERE lab_id=%s AND action='agent.answer' ORDER BY occurred_at DESC LIMIT 1",(lab,)).fetchone()
        writes=db.execute('SELECT (SELECT count(*) FROM reservations WHERE lab_id=%s)+(SELECT count(*) FROM work_orders WHERE lab_id=%s) AS n',(lab,lab)).fetchone()['n']
    result={'mode':'real provider; real isolated PostgreSQL/MCP; no knowledge documents; embedding skipped','calls':calls,'events':events,'audit':dict(audit),'business_writes':writes}
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    assert audit['result']=='answered',audit['usage']
    assert writes==0
    assert {e['data']['name'] for e in events if e['event']=='event: tool' and e['data'].get('status')=='success'}=={'query_devices','query_availability'}
