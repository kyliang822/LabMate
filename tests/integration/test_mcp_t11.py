import asyncio
import secrets
import socket
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.app.async_tasks.service import connect
from backend.app.services.action_drafts import credential
from mcp_server.server import EXPECTED, app
from mcp_server.tools import WRITES
from tests.integration.test_reservation_api import booking  # noqa: F401
from tests.integration.test_work_orders import repair  # noqa: F401


@pytest.fixture(scope='module')
def endpoint():
    key = secrets.token_urlsafe(32)
    with pytest.MonkeyPatch.context() as patch, socket.socket() as listener:
        patch.setenv('LABMATE_MCP_SERVICE_KEY', key)
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', lifespan='on'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            until = time.monotonic() + 8
            while not server.started and thread.is_alive() and time.monotonic() < until:
                time.sleep(.02)
            assert server.started
            yield f'http://127.0.0.1:{port}/mcp', key
        finally:
            server.should_exit = True
            thread.join(8)
            assert not thread.is_alive()


def actor_headers(request, who, key, approval=None):
    # Reuse fixture authentication by recovering the Bearer header from the in-process HTTP request.
    actor = request('GET', '/devices', who=who)
    assert actor.status_code == 200
    return {'Authorization': actor.request.headers['Authorization'], 'X-LabMate-Service': key,
            **({'X-LabMate-Approval': approval} if approval else {})}


@asynccontextmanager
async def client(endpoint, headers):
    async with httpx.AsyncClient(headers=headers, timeout=15, trust_env=False) as http:
        async with streamable_http_client(endpoint[0], http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def call(session, name, args, expect='ok'):
    result = await session.call_tool(name, args)
    envelope = result.structuredContent
    assert envelope['code'] == expect and bool(result.isError) == (expect != 'ok'), envelope
    assert envelope['request_id']
    return envelope


def terms(device):
    start = datetime.now(timezone.utc) + timedelta(hours=2)
    return {'device_id': str(device), 'start_at': start.isoformat(),
            'end_at': (start + timedelta(hours=1)).isoformat()}


def approve(request, draft):
    response = request('POST', f"/action-drafts/{draft['draft_id']}/approve-mcp",
                       payload={'confirmation_token': draft['confirmation_token']})
    assert response.status_code == 200, response.text
    return response.json()['approval']


def test_transport_discovery_auth_validation_and_read_timeout(endpoint, repair):  # noqa: F811
    request, device, _, _ = repair
    headers = actor_headers(request, 'owner', endpoint[1])

    async def run():
        async with httpx.AsyncClient(trust_env=False) as http:
            for credentials in ({}, {'X-LabMate-Service': endpoint[1]},
                                {'Authorization': headers['Authorization']},
                                {**headers, 'Authorization': 'Bearer invalid'}):
                response = await http.post(endpoint[0], headers=credentials, json={
                    'jsonrpc': '2.0', 'method': 'initialize', 'id': 1, 'params': {}})
                assert response.status_code == 401
        async with client(endpoint, headers) as session:
            found = await session.list_tools()
            assert {tool.name: set(tool.inputSchema['properties']) for tool in found.tools} == EXPECTED
            assert all(tool.inputSchema['additionalProperties'] is False for tool in found.tools)
            reply = await call(session, 'query_devices', {'name': 'fictional', 'status': 'available'})
            assert [item['device_id'] for item in reply['data']['items']] == [str(device)]
            await call(session, 'query_devices', {'role': 'admin'}, 'invalid_parameters')
            await call(session, 'query_availability', {'device_id': 'bad'}, 'invalid_parameters')
            await call(session, 'missing', {}, 'unknown_tool')
            assert (await call(session, 'query_availability', terms(device)))['data']['available']
            with connect() as db:
                db.execute('LOCK TABLE devices IN ACCESS EXCLUSIVE MODE')
                start = time.monotonic()
                error = await call(session, 'query_devices', {}, 'tool_timeout')
                assert error['status'] == 'dependency_error' and time.monotonic() - start < 10
            assert (await call(session, 'query_devices', {}))['data']['items']
        async with client(endpoint, actor_headers(request, 'foreign', endpoint[1])) as session:
            await call(session, 'query_availability', terms(device), 'not_found')

    asyncio.run(run())


def test_booking_approval_boundary_and_shared_idempotency(endpoint, repair):  # noqa: F811
    request, device, _, lab = repair
    window = terms(device)
    draft = request('POST', '/reservations', key='mcp-booking', payload=window).json()
    payload = {'draft_id': draft['draft_id'], 'idempotency_key': 'mcp-confirm'}
    proof = approve(request, draft)

    async def run():
        async with client(endpoint, actor_headers(request, 'owner', endpoint[1])) as session:
            await call(session, 'create_reservation', {**payload, 'confirmed': True}, 'invalid_parameters')
            await call(session, 'create_reservation', payload, 'approval_required')
        for who, token, expected in [('foreign', proof, 'not_found'),
                                     ('owner', draft['confirmation_token'], 'invalid_confirmation'),
                                     ('owner', proof[:-1] + ('0' if proof[-1] != '0' else '1'), 'invalid_confirmation')]:
            async with client(endpoint, actor_headers(request, who, endpoint[1], token)) as session:
                await call(session, 'create_reservation', payload, expected)
        assert request('GET', '/reservations').json() == {'items': []}
        async with client(endpoint, actor_headers(request, 'owner', endpoint[1], proof)) as session:
            await call(session, 'create_work_order', payload, 'draft_operation_mismatch')
            with connect() as db:
                db.execute('LOCK TABLE reservations IN ACCESS EXCLUSIVE MODE')
                error = await call(session, 'create_reservation', payload, 'tool_timeout')
                assert error['status'] == 'dependency_error'
            result = (await call(session, 'create_reservation', payload))['data']
            assert (await call(session, 'create_reservation', payload))['data'] == result
            await call(session, 'create_reservation', {**payload, 'idempotency_key': 'new-key'},
                       'draft_expired_or_consumed')
            assert not (await call(session, 'query_availability', window))['data']['available']
        replay = request('POST', f"/action-drafts/{draft['draft_id']}/confirm", key=payload['idempotency_key'],
                         payload={'confirmation_token': draft['confirmation_token']})
        assert replay.json() == result
        cancel = request('POST', f"/reservations/{result['reservation_id']}/cancel",
                         key='cancel-draft', payload={}).json()
        async with client(endpoint, actor_headers(request, 'owner', endpoint[1], approve(request, cancel))) as session:
            cancelled = await call(session, 'cancel_reservation',
                                   {'draft_id': cancel['draft_id'], 'idempotency_key': 'cancel-confirm'})
            assert cancelled['data']['status'] == 'cancelled'
            assert (await call(session, 'query_availability', window))['data']['available']
        with connect() as db:
            assert db.execute('SELECT count(*) AS n FROM reservation_audit WHERE lab_id=%s',
                              (lab,)).fetchone()['n'] == 2

    asyncio.run(run())


def test_work_order_approval_expiry_changes_and_scope(endpoint, repair):  # noqa: F811
    request, device, _, lab = repair
    payload = {'device_id': str(device), 'symptom': 'Fixture', 'troubleshooting': 'None'}
    bad = request('POST', '/work-orders', key='bad-work-order', payload=payload).json()
    bad_proof = approve(request, bad)
    expired = request('POST', '/work-orders', key='expired-work-order', payload=payload).json()
    with connect() as db:
        db.execute("UPDATE reservation_drafts SET parameters=parameters || '{\"symptom\":\"changed\"}'::jsonb WHERE id=%s",
                   (bad['draft_id'],))
        row = db.execute("UPDATE reservation_drafts SET expires_at=now()-interval '1 minute' WHERE id=%s RETURNING *",
                         (expired['draft_id'],)).fetchone()
        expired_proof = credential(db, row, mcp=True)

    async def run():
        for item, proof, expected in [(bad, bad_proof, 'invalid_confirmation'),
                                      (expired, expired_proof, 'draft_expired_or_consumed')]:
            async with client(endpoint, actor_headers(request, 'owner', endpoint[1], proof)) as session:
                await call(session, 'create_work_order', {'draft_id': item['draft_id'], 'idempotency_key': 'blocked'},
                           expected)
        draft = request('POST', '/work-orders', key='work-order', payload=payload).json()
        write = {'draft_id': draft['draft_id'], 'idempotency_key': 'work-confirm'}
        async with client(endpoint, actor_headers(request, 'owner', endpoint[1], approve(request, draft))) as session:
            created = (await call(session, 'create_work_order', write))['data']
            assert created == (await call(session, 'create_work_order', write))['data']
            read = {'work_order_id': created['work_order_id']}
            ticket = (await call(session, 'query_work_order_status', read))['data']
            assert ticket['status'] == 'pending' and len(ticket['history']) == 1
        for who in ('foreign', 'colleague'):
            async with client(endpoint, actor_headers(request, who, endpoint[1])) as session:
                await call(session, 'query_work_order_status', read, 'not_found')
        with connect() as db:
            assert db.execute('SELECT count(*) AS n FROM work_orders WHERE lab_id=%s', (lab,)).fetchone()['n'] == 1

    asyncio.run(run())


def test_malformed_tool_result_rolls_back_write(endpoint, repair, monkeypatch):  # noqa: F811
    request, device, _, lab = repair
    draft = request('POST', '/work-orders', key='invalid-result-draft', payload={
        'device_id': str(device), 'symptom': 'Fixture display', 'troubleshooting': 'Checked connection',
    }).json()
    headers = actor_headers(request, 'owner', endpoint[1], approve(request, draft))
    operation, original = WRITES['create_work_order']

    def malformed(db, actor, item, request_id):
        original(db, actor, item, request_id)
        return {'unexpected': 'untrusted response'}

    async def run():
        async with client(endpoint, headers) as session:
            args = {'draft_id': draft['draft_id'], 'idempotency_key': 'invalid-result'}
            monkeypatch.setitem(WRITES, 'create_work_order', (operation, malformed))
            reply = await call(session, 'create_work_order', args, 'invalid_tool_result')
            assert reply['status'] == 'dependency_error' and 'data' not in reply
            with connect() as db:
                assert db.execute('SELECT count(*) n FROM work_orders WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0
                assert db.execute('SELECT count(*) n FROM work_order_audit WHERE draft_id=%s',
                                  (draft['draft_id'],)).fetchone()['n'] == 0
                assert db.execute('SELECT consumed_at FROM reservation_drafts WHERE id=%s',
                                  (draft['draft_id'],)).fetchone()['consumed_at'] is None
            monkeypatch.setitem(WRITES, 'create_work_order', (operation, original))
            assert (await call(session, 'create_work_order', args))['data']['status'] == 'pending'

    asyncio.run(run())
