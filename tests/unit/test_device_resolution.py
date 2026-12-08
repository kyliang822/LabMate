import asyncio

import pytest

from backend.app import device_resolution as resolver


@pytest.mark.parametrize(('description', 'answer', 'expected'), [
    ('请预约蓝台离心机', None, 'a'),
    ('靠窗的那台', '1', 'b'),
    ('那台机器', 'null', None),
    ('那台机器', '999', None),
    ('那台机器', 'true', None),
    ('实验室的资料使用规定是什么', '"general"', 'general'),
])
def test_device_reference_only_returns_catalog_candidates(monkeypatch, description, answer, expected):
    def catalog(actor, limit):
        assert actor == {'lab_id': 'demo'} and limit == 100
        return [{'name': '蓝台离心机', 'device_id': 'a'}, {'name': '光谱仪', 'location': '靠窗', 'device_id': 'b'}]

    async def model(*args):
        assert answer is not None, 'An explicit unique name needs no model call'
        return {'choices': [{'finish_reason': 'stop', 'message': {'content': answer}}]}

    monkeypatch.setattr(resolver.reservation_service, 'devices', catalog)
    monkeypatch.setattr(resolver.qa_provider, 'configuration', lambda prefix: ('demo',))
    monkeypatch.setattr(resolver.qa_provider, 'request', model)
    result = asyncio.run(resolver.resolve({'lab_id': 'demo'}, resolver.DeviceReference(text=description)))
    assert result.get('device_id', result.get('scope')) == expected
    if expected is None:
        assert '补充设备名称' in result['message']
