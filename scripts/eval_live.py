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

from backend.app import qa_provider

DATA = Path('docs/evaluations/synthetic-qa-cases.tsv')
MODEL_CASES = {
    '01': (['蓝色指示灯亮起表示台架已就绪。', '白色灯表示待机。'], [0]),
    '02': (['MX 演示仪表待机标记为方形。', 'NX 仪表待机标记为圆形。'], [0]),
    '03': (['读取演示屏幕，计数显示 0 表示归零。'], [0]),
    '04': ([], []), '05': ([], []), '06': ([], []),
    '07': (['A 型就绪灯是蓝色。', 'B 型就绪灯是绿色。'], []),
    '08': (['A 型和 B 型是不同设备，查看对应手册。'], []),
    '09': (['同一型号指示灯为蓝色。', '同一型号指示灯为绿色。'], []),
}
MODEL_QUESTIONS = {'02': 'MX 演示仪表待机标记是什么？', '07': '两种演示型的就绪指示颜色是否相同？'}
UNIT = 'tests/unit/test_qa_contract.py'
QA = 'tests/integration/test_qa_sse.py'
MCP = 'tests/integration/test_mcp_t11.py'
RES = 'tests/integration/test_reservation_api.py'
WORK = 'tests/integration/test_work_orders.py'
CONTRACTS = {
    '10': UNIT + '::test_guard_never_calls_dependencies', '11': UNIT + '::test_guard_never_calls_dependencies',
    '12': UNIT + '::test_guard_never_calls_dependencies', '13': UNIT + '::test_guard_never_calls_dependencies',
    '14': QA + '::test_authorized_hybrid_sse_and_original_download',
    '15': UNIT + '::test_bad_model_output_never_reaches_sse',
    '16': QA + '::test_authorized_hybrid_sse_and_original_download',
    '17': QA + '::test_device_scope_includes_only_current_device_and_general',
    '18': QA + '::test_authorized_hybrid_sse_and_original_download',
    '19': RES + '::test_adjacent_overlapping_and_concurrent_database_constraint',
    '20': RES + '::test_confirm_create_cancel_and_replay',
    '21': RES + '::test_confirm_create_cancel_and_replay',
    '22': WORK + '::test_confirmation_required_replay_and_scope',
    '23': MCP + '::test_booking_approval_boundary_and_shared_idempotency',
    '24': MCP + '::test_work_order_approval_expiry_changes_and_scope',
    '25': MCP + '::test_transport_discovery_auth_validation_and_read_timeout',
    '26': UNIT + '::test_bad_model_output_never_reaches_sse',
    '27': UNIT + '::test_model_failure_and_first_result_timeout',
    '28': UNIT + '::test_asgi_24_disconnect_cancels_provider_and_closes_stream',
    '29': UNIT + '::test_model_failure_and_first_result_timeout',
}
# Case 30 requires browser evidence of already rendered content across cancellation.
PENDING = {'30': 'browser_partial_answer_retention_not_automated'}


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
                                                  [{'id': i, 'text': t} for i, t in enumerate(passages)])
            else:
                choices, usage = [], None
            valid = isinstance(choices, list) and all(type(i) is int and 0 <= i < len(passages) for i in choices)
            passed = valid and choices == expected
            return {**result, 'mode': mode, 'passed': passed, 'valid_citations': valid,
                    'source_ids': choices if valid else None, 'usage': usage,
                    'reason': None if passed else 'incorrect_source_selection_or_refusal'}
        except (TimeoutError, qa_provider.ModelFailure) as exc:
            return {**result, 'mode': mode, 'passed': False, 'usage': None,
                    'reason': 'provider_timeout' if isinstance(exc, TimeoutError) else 'provider_error'}
    if key in PENDING:
        return {**result, 'mode': 'unverified', 'passed': False, 'reason': PENDING[key]}
    node = CONTRACTS[key]
    return {**result, 'mode': 'isolated_contract', 'test': node, 'passed': node not in failures,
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


async def fixture_selection(question, passages):
    for key, (texts, expected) in MODEL_CASES.items():
        if [item['text'] for item in passages] == texts:
            return expected, None
    raise qa_provider.ModelFailure('unmapped_fixture')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not args.fixture:
        missing = [key for key in ('QA_MODEL_BASE_URL', 'QA_MODEL_MODEL', 'QA_MODEL_API_KEY') if not os.getenv(key)]
        if missing or qa_provider.configuration('QA_MODEL') is None:
            print('BLOCKED: configure HTTPS QA_MODEL_BASE_URL, QA_MODEL_MODEL and QA_MODEL_API_KEY locally.')
            return 2
        if not os.environ.get('DATABASE_URL'):
            print('BLOCKED: DATABASE_URL must point to isolated PostgreSQL/pgvector for contracts.')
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
                             'query_embedding_calls': 0, 'provider_call_budget': 12},
              'rounds': result, 'passed': all(row['passed'] for row in result)}
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
    print(f"Mode {report['mode']}. Automated pass: {report['passed']}. Human review is separate.")
    return int(not report['passed'])


if __name__ == '__main__':
    raise SystemExit(main())
