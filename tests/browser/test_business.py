"""Real Chromium -> actual static Vue build -> FastAPI -> isolated PostgreSQL."""
import json
import re
import asyncio
import hashlib
import os
import shutil
import secrets
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
import uvicorn
from starlette.staticfiles import StaticFiles
from starlette.responses import JSONResponse
from starlette.applications import Starlette
from starlette.routing import Mount

from backend.app import qa_provider, qa_api
from contextlib import aclosing
from backend.app.async_tasks.service import connect, submit
from worker import tasks
from backend.app.lesson08_service import password_hash
from backend.app.main import app
from tests.integration.test_async_foundation import setup  # noqa: F401
from tests.integration.test_reservation_api import booking  # noqa: F401
from tests.integration.test_work_orders import repair  # noqa: F401
from tests.integration.test_mcp_t11 import endpoint  # noqa: F401


def test_mobile_business_roundtrip(repair, endpoint, monkeypatch):  # noqa: F811
    _, device, _, lab = repair
    if not Path('web/dist/index.html').exists():
        pytest.fail('Build web first; a placeholder page is not a browser test')
    node = os.environ.get('NODE_EXECUTABLE') or shutil.which('node')
    if not node:
        pytest.fail('Node.js is required for real browser acceptance')
    username, password = 'browser_' + uuid4().hex, uuid4().hex
    with connect() as db:
        db.execute('INSERT INTO auth_signing_keys VALUES (1,%s) ON CONFLICT DO NOTHING',(secrets.token_bytes(32),))
        db.execute("UPDATE devices SET name='Fictional scope' WHERE id=%s", (device,))
        db.execute("UPDATE app_users SET login_name=%s,password_hash=%s WHERE lab_id=%s AND role='admin'",
                   (username,password_hash(password),lab))
    with connect() as db:
        actor=db.execute("SELECT * FROM app_users WHERE lab_id=%s AND role='admin'",(lab,)).fetchone()
    monkeypatch.setattr(tasks,'embed_chunks',lambda chunks: ('fixture',2,[[1.,0.] for _ in chunks]))
    task=submit(actor,device,uuid4().hex,b'calibration: verify the blue demo indicator.', '.txt',uuid4(),filename='浏览器演示指导.txt')
    assert tasks.process_material(task)=='ready'
    with connect() as db:
        material=db.execute('SELECT material_id FROM searchable_chunks WHERE lab_id=%s',(lab,)).fetchone()['material_id']

    async def vector(question):
        return None

    async def select(question, passages):
        return [0]

    async def managed_stream(messages,tools):
        results=[m for m in messages if m['role']=='tool']
        if tools or results:
            if not results:
                yield {'tool_calls':[{'index':0,'function':{'name':'t0','arguments':'{}'}}]}
            elif len(results)==1:
                yield {'tool_calls':[{'index':0,'function':{'name':'t1','arguments':json.dumps({'device_id':str(device),'start_at':start.isoformat(),'end_at':(start+timedelta(hours=1)).isoformat()})}}]}
            else:
                yield {'content':'设备已核对[1]，该时段可用[2]。本次只查询。'}
            return
        yield {'content':'已查到校验资料[1]。'}
        await asyncio.sleep(.15)
        yield {'content':'请核对演示设备。'}

    monkeypatch.setattr(qa_provider,'stream_chat',managed_stream)
    monkeypatch.setattr(qa_provider,'embedding',vector)
    monkeypatch.setattr(qa_provider,'select',select)
    original_answer=qa_api.answer

    async def controlled_answer(*args, **kwargs):
        async with aclosing(original_answer(*args,**kwargs)) as stream:
            async for event in stream:
                yield event
                if event.startswith('event: delta'):
                    # Delay inside the iterator, so the real DisconnectStream
                    # listener must cancel and close it on browser abort.
                    await asyncio.Future()

    monkeypatch.setattr(qa_api,'answer',controlled_answer)
    static = Starlette(routes=[Mount('/', StaticFiles(directory='web/dist',html=True))])

    async def application(scope, receive, send):
        if scope.get('path') == '/__test__/expire-session':
            headers = dict(scope.get('headers', []))
            supplied = headers.get(b'authorization', b'').decode().removeprefix('Bearer ')
            with connect() as db:
                db.execute('''UPDATE access_tokens SET expires_at=now()-interval '1 second'
                    WHERE digest=%s AND user_id IN (SELECT id FROM app_users WHERE login_name=%s AND lab_id=%s)''',
                    (hashlib.sha256(supplied.encode()).hexdigest(),username,lab))
            await JSONResponse({'status':'expired'})(scope,receive,send)
            return
        if scope['type'] == 'lifespan' or scope.get('path','').startswith('/api/'):
            await app(scope,receive,send)
        else:
            await static(scope,receive,send)

    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(application,log_level='warning',timeout_graceful_shutdown=3))
        thread = threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        thread.start()
        try:
            until=time.monotonic()+8
            while not server.started and thread.is_alive() and time.monotonic()<until:
                time.sleep(.02)
            assert server.started
            start=(datetime.now(ZoneInfo('Asia/Shanghai'))+timedelta(days=2)).replace(hour=10,minute=0,second=0,microsecond=0)
            fixture={'url':f'http://127.0.0.1:{port}','device':str(device),'material':str(material),'username':username,'password':password,
                     'mcp_url':endpoint[0],'start':start.strftime('%Y-%m-%dT%H:%M'),'end':(start+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')}
            result=subprocess.run([node,'tests/e2e/business.mjs'],input=json.dumps(fixture),
                                  text=True,capture_output=True,timeout=100)
            safe_stderr=re.sub(r'v1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+','[REDACTED]',result.stderr).replace(password,'[REDACTED]')
            assert result.returncode==0,safe_stderr
            browser=json.loads(result.stdout)
            assert browser['passed'] is True
            if os.getenv('BROWSER_EVIDENCE_OUTPUT'):
                evidence={**browser['sse'], 'component_sha256':hashlib.sha256(Path('web/src/QuestionAnswer.vue').read_bytes()).hexdigest(),
                          'provider':'deterministic fixture, actual API and PostgreSQL', 'viewport':'390x844'}
                Path(os.environ['BROWSER_EVIDENCE_OUTPUT']).write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
            with connect() as db:
                assert db.execute("SELECT count(*) AS n FROM reservations WHERE lab_id=%s AND status='cancelled'",(lab,)).fetchone()['n']==1
                assert db.execute("SELECT count(*) AS n FROM work_orders WHERE lab_id=%s AND status='closed'",(lab,)).fetchone()['n']==1
                # Original create/cancel plus the owned booking used for the fault alert.
                assert db.execute('SELECT count(*) AS n FROM reservation_audit WHERE lab_id=%s',(lab,)).fetchone()['n']==3
                assert db.execute("SELECT count(*) AS n FROM reservations WHERE lab_id=%s AND status='active'",(lab,)).fetchone()['n']==1
                assert db.execute("SELECT count(*) AS n FROM work_orders WHERE lab_id=%s AND status='pending'",(lab,)).fetchone()['n']==1
                assert db.execute('SELECT count(*) AS n FROM device_audit WHERE lab_id=%s',(lab,)).fetchone()['n']==7
                assert db.execute("SELECT count(*) AS n FROM conversation_turns t JOIN conversations c ON c.id=t.conversation_id WHERE c.lab_id=%s AND t.status='interrupted'",(lab,)).fetchone()['n']==1
        finally:
            server.should_exit=True
            thread.join(8)
            with connect() as db:
                db.execute('DELETE FROM conversations WHERE lab_id=%s',(lab,))
                db.execute('UPDATE materials SET device_id=NULL WHERE device_id=%s',(device,))
                db.execute('UPDATE material_versions SET device_id=NULL WHERE device_id=%s',(device,))
                db.execute("DELETE FROM devices WHERE lab_id=%s AND id<>%s",(lab,device))
                db.execute('DELETE FROM login_buckets WHERE name_hash=encode(sha256(%s::bytea),\'hex\')',(username,))

            assert not thread.is_alive()
