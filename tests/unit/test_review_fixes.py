import asyncio
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import qa_api, qa_repository
from backend.app.main import app, authenticated


def test_availability_rejects_naive_and_reversed_times():
    app.dependency_overrides[authenticated] = lambda: {'id': uuid4()}
    try:
        with TestClient(app) as client:
            path = f'/api/v1/devices/{uuid4()}/availability'
            for start, end in [('2030-01-01T10:00:00', '2030-01-01T11:00:00'),
                               ('2030-01-01T12:00:00Z', '2030-01-01T11:00:00Z')]:
                reply = client.get(path, params={'start_at': start, 'end_at': end})
                assert reply.status_code == 422
                assert reply.json()['code'] in ('invalid_parameters', 'invalid_time_interval')
    finally:
        app.dependency_overrides.clear()


def test_safety_turn_is_persisted_without_model(monkeypatch):
    saved = []
    monkeypatch.setattr(qa_repository, 'history', lambda *args: [])
    monkeypatch.setattr(qa_repository, 'save_turn', lambda *args: saved.append(args))
    conversation = uuid4()

    async def run():
        return [event async for event in qa_api.answer(
            {}, qa_api.Question(question='设备冒烟'), uuid4(), conversation)]

    frames = asyncio.run(run())
    assert 'safety_redirect' in frames[-1]
    assert saved[0][1] == conversation
    assert saved[0][-1] == 'safety_redirect'
    assert saved[0][-2] == []
    assert '联系实验室管理员' in saved[0][-3][0]


def test_history_requires_login_and_bounded_limit():
    with TestClient(app) as client:
        assert client.get(f'/api/v1/conversations/{uuid4()}/messages').status_code == 401
    app.dependency_overrides[authenticated] = lambda: {'id': uuid4()}
    try:
        with TestClient(app) as client:
            assert client.get(f'/api/v1/conversations/{uuid4()}/messages?limit=51').status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_model_draft_cannot_inject_confirmation_or_change_device(monkeypatch):
    import json
    from ai_service.agent.assistant import DraftRequest, extract
    from backend.app import qa_provider
    from fastapi import HTTPException
    import pytest

    monkeypatch.setattr(qa_provider, 'configuration', lambda _: ('https://fixture.invalid', 'fixture', 'test'))

    async def malicious(*args):
        return {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({
            'start_at': '2030-01-01T10:00:00+08:00', 'end_at': '2030-01-01T11:00:00+08:00',
            'confirmation_token': 'invented', 'device_id': str(uuid4())})}}]}

    monkeypatch.setattr(qa_provider, 'request', malicious)
    with pytest.raises(HTTPException) as error:
        asyncio.run(extract(DraftRequest(operation='reservation', device_id=uuid4(), text='预约')))
    assert error.value.status_code == 422


def test_assistant_only_prepares_draft_and_missing_fields_do_not_write(monkeypatch):
    from backend.app import assistant_api
    from backend.app.schemas.work_order import WorkOrderInput
    from backend.app.services import action_drafts
    actor = {'id': uuid4(), 'lab_id': uuid4(), 'role': 'user'}
    device = uuid4()
    calls = []
    app.dependency_overrides[authenticated] = lambda: actor
    monkeypatch.setattr(qa_repository, 'authorize_device', lambda *args: None)
    monkeypatch.setattr(action_drafts, 'prepare', lambda *args: calls.append(args) or {'draft_id': 'fixture'})

    async def missing(query):
        return None

    monkeypatch.setattr(assistant_api, 'extract', missing)
    try:
        with TestClient(app) as client:
            body = {'operation': 'repair', 'device_id': str(device), 'text': '打印机卡纸，尚未排查'}
            headers = {'Idempotency-Key': 'fixture'}
            reply = client.post('/api/v1/assistant/drafts', json=body, headers=headers)
            assert reply.json()['status'] == 'needs_information' and not calls

            async def extracted(query):
                return WorkOrderInput(device_id=query.device_id, symptom='打印机卡纸', troubleshooting='尚未排查')

            monkeypatch.setattr(assistant_api, 'extract', extracted)
            reply = client.post('/api/v1/assistant/drafts', json=body, headers=headers)
            assert reply.json()['status'] == 'draft'
            assert calls[0][0] == actor and calls[0][1] == 'work_order'
            assert calls[0][2]['device_id'] == str(device)
            assert calls[0][2]['troubleshooting'] == '尚未排查'
            assert 'confirmation_token' not in calls[0][2]
    finally:
        app.dependency_overrides.clear()


def test_skill_registry_rejects_write_tool_expansion(monkeypatch):
    import json
    from pathlib import Path
    import pytest
    from ai_service.skills import contracts
    data=json.loads(Path('ai_service/skills/contracts.json').read_text())
    data['troubleshooting']['tools']=['create_work_order']
    monkeypatch.setattr(Path,'read_text',lambda *args,**kwargs: json.dumps(data))
    with pytest.raises(ValueError,match='skill_tool_policy_violation'):
        contracts.load()


def test_draft_intent_inferred_without_operation(monkeypatch):
    import json
    from ai_service.agent.assistant import DraftRequest, extract
    from backend.app import qa_provider
    from backend.app.schemas.reservation import ReservationInput
    from backend.app.schemas.work_order import WorkOrderInput

    monkeypatch.setattr(qa_provider, 'configuration', lambda _: ('fixture',))
    for fields, expected in [
        ({'operation':'reservation','start_at':'2030-01-01T10:00:00+08:00',
          'end_at':'2030-01-01T11:00:00+08:00'}, ReservationInput),
        ({'operation':'repair','symptom':'无法开机','troubleshooting':'尚未排查'}, WorkOrderInput),
        ({'operation':None}, type(None)),
    ]:
        async def model(*args):
            return {'choices':[{'finish_reason':'stop','message':{'content':json.dumps(fields)}}]}
        monkeypatch.setattr(qa_provider,'request',model)
        result=asyncio.run(extract(DraftRequest(device_id=uuid4(),text='实验室设备请求')))
        assert isinstance(result, expected)
