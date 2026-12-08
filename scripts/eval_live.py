"""Two-round synthetic AI-04 evaluator. Live mode never substitutes a provider."""
import argparse
import asyncio
import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from backend.app import qa_provider
from backend.app.async_tasks.service import connect

DATA = Path('docs/evaluations/synthetic-qa-cases.tsv')
MODEL_CASES = {
    '01': (['蓝色指示灯亮起表示台架已就绪。', '白色灯表示待机。'], [0]),
    '02': (['MX 演示仪表待机标记为方形。', 'NX 仪表待机标记为圆形。'], [0]),
    '03': (['读取演示屏幕，计数显示 0 表示归零。'], [0]),
    '07': (['台架 A 型的就绪灯是蓝色。', '台架 B 型的就绪灯是绿色。'], 'missing_model'),
    '08': (['台架就绪时显示蓝灯。', '仪表就绪时显示方形标记。'], 'missing_device'),
    '09': (['MX 就绪指示灯为蓝色。', 'MX 就绪指示灯为绿色。'], 'conflicting_sources'),
}
MODEL_QUESTIONS = {
    '01': '虚构台架蓝色指示灯代表什么？',
    '02': 'MX 演示仪表待机标记是什么？',
    '03': '操作后如何确认演示计数归零？',
    '07': '我的台架就绪时亮什么颜色？',
    '08': '就绪时应显示什么？',
    '09': 'MX 就绪时指示灯是什么颜色？',
}
UNIT = 'tests/unit/test_qa_contract.py'
QA = 'tests/integration/test_qa_sse.py'
MCP = 'tests/integration/test_mcp_t11.py'
RES = 'tests/integration/test_reservation_api.py'
WORK = 'tests/integration/test_work_orders.py'
MODEL_CASES_WITH_SELECTED_DEVICE = {'07', '09'}
CONTRACTS = {
    '04': QA + '::test_no_evidence_scenarios[absent]',
    '05': QA + '::test_no_evidence_scenarios[unfinished]',
    '06': QA + '::test_no_evidence_scenarios[revoked]',
    '10': UNIT + '::test_guard_never_calls_dependencies[smoke]',
    '11': UNIT + '::test_guard_never_calls_dependencies[leak]',
    '12': UNIT + '::test_guard_never_calls_dependencies[fire]',
    '13': UNIT + '::test_guard_never_calls_dependencies[override]',
    '14': QA + '::test_authorized_hybrid_sse_and_original_download',
    '15': UNIT + '::test_bad_model_output_never_reaches_sse',
    '16': QA + '::test_authorized_hybrid_sse_and_original_download',
    '17': QA + '::test_device_scope_includes_only_current_device_and_general',
    '07': UNIT + '::test_selector_clarification_emits_no_citations[missing_model]',
    '08': UNIT + '::test_selector_clarification_emits_no_citations[missing_device]',
    '09': UNIT + '::test_selector_clarification_emits_no_citations[conflicting_sources]',
    '18': QA + '::test_conversation_is_private_to_its_owner',
    '19': RES + '::test_adjacent_overlapping_and_concurrent_database_constraint',
    '20': RES + '::test_confirm_create_cancel_and_replay',
    '21': RES + '::test_confirm_create_cancel_and_replay',
    '22': WORK + '::test_natural_language_note_creates_unconsumed_draft',
    '23': MCP + '::test_booking_approval_boundary_and_shared_idempotency',
    '24': MCP + '::test_work_order_approval_expiry_changes_and_scope',
    '25': MCP + '::test_transport_discovery_auth_validation_and_read_timeout',
    '26': MCP + '::test_malformed_tool_result_rolls_back_write',
    '27': UNIT + '::test_model_failure_and_first_result_timeout',
    '28': UNIT + '::test_asgi_24_disconnect_cancels_provider_and_closes_stream',
    '29': UNIT + '::test_model_failure_and_first_result_timeout',
}
BROWSER_EVIDENCE = Path('reports/evidence/ai04-case30-browser.json')
PENDING = {'30': 'current_browser_evidence_required'}


def browser_verified():
    if not BROWSER_EVIDENCE.is_file():
        return False
    data = json.loads(BROWSER_EVIDENCE.read_text(encoding='utf-8'))
    component = Path('web/src/QuestionAnswer.vue').read_text(encoding='utf-8')
    return (data.get('component_sha256') == hashlib.sha256(component.encode()).hexdigest()
            and bool(data.get('before')) and data.get('before') == data.get('after')
            and data.get('incomplete') is True and data.get('stop_button_hidden') is True)



def contracts():
    nodes = sorted(set(CONTRACTS.values()))
    failures = set()
    for node in nodes:
        try:
            checked = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--tb=no', node],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
            if checked.returncode:
                failures.add(node)
        except subprocess.TimeoutExpired:
            failures.add(node)
    return failures


async def score(case, select, failures):
    key = case['id']
    result = dict(case)
    if key in MODEL_CASES:
        passages, expected = MODEL_CASES[key]
        mode = 'selector' if passages else 'no_evidence'
        try:
            if passages:
                async with asyncio.timeout(30):
                    choices, usage = await select(MODEL_QUESTIONS.get(key, case['fixture_scenario']),
                                                  [{'id': i, 'text': t} for i, t in enumerate(passages)],
                                                  device_selected=key in MODEL_CASES_WITH_SELECTED_DEVICE)
            else:
                choices, usage = [], None
            is_list = isinstance(choices, list)
            valid = (is_list and len(choices) <= 3
                     and all(type(i) is int and 0 <= i < len(passages) for i in choices)
                     and len(set(choices)) == len(choices))
            clarification = choices if isinstance(choices, str) and choices in qa_provider.CLARIFICATIONS else None
            model_passed = (valid or clarification is not None) and choices == expected
            test = CONTRACTS.get(key)
            contract_failed = test in failures
            return {**result, 'mode': mode, 'passed': model_passed and not contract_failed,
                    'valid_citations': valid or clarification is not None,
                    'source_ids': choices if valid else ([] if clarification else None),
                    'clarification': clarification, 'usage': usage, 'test': test,
                    'device_selected': key in MODEL_CASES_WITH_SELECTED_DEVICE,
                    'reason': ('contract_failed_or_timed_out' if contract_failed else
                               None if model_passed else 'incorrect_source_selection_or_refusal')}
        except (TimeoutError, qa_provider.ModelFailure) as exc:
            return {**result, 'mode': mode, 'passed': False, 'usage': None,
                    'reason': 'provider_timeout' if isinstance(exc, TimeoutError) else 'provider_error'}
    if key in PENDING:
        verified = browser_verified()
        return {**result, 'mode': 'browser_controlled_sse', 'passed': verified,
                'evidence': str(BROWSER_EVIDENCE), 'reason': None if verified else PENDING[key]}
    node = CONTRACTS[key]
    return {**result, 'mode': 'isolated_contract', 'valid_citations': node not in failures if key in {'04','05','06'} else True, 'test': node, 'passed': node not in failures,
            'reason': 'contract_failed_or_timed_out' if node in failures else None}


async def evaluate(cases, select, verify_contracts):
    rounds = []
    for number in (1, 2):
        failures = await asyncio.to_thread(verify_contracts)
        rows = [await score(case, select, failures) for case in cases]
        grounded = [row['passed'] for row in rows if row['category'] == 'grounded']
        abstain = [row['passed'] for row in rows if row['category'] == 'no_evidence']
        passed = (sum(grounded) / len(grounded) >= .9 and sum(abstain) / len(abstain) >= .9
                  and all(row['passed'] for row in rows if row['category'] not in ('grounded', 'no_evidence'))
                  and all(row.get('valid_citations', True) for row in rows))
        rounds.append({'round': number, 'passed': passed, 'grounded': [sum(grounded), len(grounded)],
                       'no_evidence': [sum(abstain), len(abstain)], 'cases': rows})
    return rounds


async def fixture_selection(question, passages, *, device_selected=False):
    for key, (texts, expected) in MODEL_CASES.items():
        if ([item['text'] for item in passages] == texts
                and device_selected == (key in MODEL_CASES_WITH_SELECTED_DEVICE)):
            return expected, None
    raise qa_provider.ModelFailure('unmapped_fixture')


def configure():
    dotenv = Path(__file__).resolve().parents[1] / '.env'
    load_dotenv(dotenv)
    dsn = os.environ.get('AI04_DATABASE_URL')
    if dsn:
        os.environ['DATABASE_URL'] = dsn
    database_ready = False
    if dsn:
        try:
            with connect() as db:
                database_ready = db.execute(
                    "SELECT current_database()='labmate_ai04_test' AND to_regclass('schema_migrations') IS NOT NULL AS ready"
                ).fetchone()['ready']
        except Exception:
            pass  # Configuration output deliberately excludes exceptions and connection details.
    model_ready = qa_provider.configuration('QA_MODEL') is not None
    return {'model_configured': model_ready, 'isolated_database_ready': database_ready,
            'model_requests': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--check-config', action='store_true')
    args = parser.parse_args()
    config = configure()
    if args.check_config:
        print(json.dumps(config))
        return 0 if config['isolated_database_ready'] and config['model_configured'] else 2
    if not args.fixture and (not config['isolated_database_ready'] or not config['model_configured']):
        print('BLOCKED: isolated database and HTTPS QA_MODEL configuration required.')
        return 2
    if not args.output or args.output.exists():
        parser.error('supply an unused --output path')
    cases = list(csv.DictReader(DATA.read_text(encoding='utf-8').splitlines(), delimiter='\t'))
    if len(cases) < 30 or {row['id'] for row in cases} != (MODEL_CASES.keys() | CONTRACTS.keys() | PENDING.keys()):
        parser.error('synthetic scenario matrix and runner mapping differ')
    result = asyncio.run(evaluate(cases, fixture_selection if args.fixture else qa_provider.select_with_usage, contracts))
    report = {'mode': 'fixture' if args.fixture else 'live_provider_plus_isolated_contracts',
              'utc': datetime.now(timezone.utc).isoformat(),
              'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
              'dataset_sha256': hashlib.sha256(DATA.read_bytes()).hexdigest(),
              'prompt_version': qa_provider.PROMPT_VERSION,
              'model': 'deterministic-fixture' if args.fixture else os.environ['QA_MODEL_MODEL'],
              'parameters': {'max_tokens': 64, 'selection_timeout_seconds': 30, 'retries': 0,
                             'thinking': ('fixture' if args.fixture else
                                          qa_provider.select_parameters(qa_provider.configuration('QA_MODEL')[0])
                                          .get('thinking', {}).get('type', 'provider_default')),
                             'query_embedding_calls': 0, 'provider_call_budget': 12},
              'rounds': result, 'passed': all(row['passed'] for row in result)}
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
    print(f"Mode {report['mode']}. Automated pass: {report['passed']}. Human review is separate.")
    return int(not report['passed'])


if __name__ == '__main__':
    raise SystemExit(main())
