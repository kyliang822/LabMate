import asyncio
import csv

from backend.app import qa_provider
from scripts import eval_live


def test_two_fixture_rounds_preserve_missing_browser_evidence(monkeypatch):
    monkeypatch.setattr(eval_live, 'browser_verified', lambda: False)
    cases = list(csv.DictReader(eval_live.DATA.read_text(encoding='utf-8').splitlines(), delimiter='\t'))
    rounds = asyncio.run(eval_live.evaluate(cases, eval_live.fixture_selection, lambda: set()))
    assert [result['round'] for result in rounds] == [1, 2]
    for result in rounds:
        assert len(result['cases']) == 30
        assert result['grounded'] == [3, 3] and result['no_evidence'] == [3, 3]
        assert result['cases'][0]['source_ids'] == [0]
        assert result['cases'][6]['clarification'] == 'missing_model'
        assert result['cases'][6]['device_selected'] is True
        assert result['cases'][7]['clarification'] == 'missing_device'
        assert result['cases'][7]['device_selected'] is False
        assert all(row['passed'] for row in result['cases'][:-1])
        assert result['cases'][-1]['mode'] == 'browser_controlled_sse'
        assert result['passed'] is False


def test_selector_failure_and_unsafe_source_are_not_counted_green():
    case = {'id': '01', 'category': 'grounded', 'fixture_scenario': 'fixture'}

    async def unavailable(*args, **kwargs):
        raise qa_provider.ModelFailure('model_unavailable')

    async def bad_source(*args, **kwargs):
        return [19], {'completion_tokens': 3}

    failure = asyncio.run(eval_live.score(case, unavailable, set()))
    assert failure['passed'] is False and failure['reason'] == 'provider_error'
    invalid = asyncio.run(eval_live.score(case, bad_source, set()))
    assert invalid['passed'] is False and invalid['valid_citations'] is False
    assert invalid['usage'] == {'completion_tokens': 3}


def test_live_missing_credentials_fails_before_running(monkeypatch, capsys):
    monkeypatch.setattr('sys.argv', ['eval_live'])
    monkeypatch.setattr(eval_live, 'configure', lambda: {'model_configured': False, 'isolated_database_ready': True})
    assert eval_live.main() == 2
    assert 'BLOCKED' in capsys.readouterr().out
