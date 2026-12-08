"""Bounded acceptance benchmark for the isolated local Compose project."""
import argparse
import hashlib
import json
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode

from scripts.permission_probe import send


def measure(workers, count, operation):
    def request(_):
        started = time.perf_counter()
        try:
            status, valid = operation()
        except (OSError, URLError, ValueError):
            status, valid = None, False
        return {'status': status, 'valid': valid, 'seconds': time.perf_counter() - started}

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        samples = list(pool.map(request, range(count)))
    elapsed = time.perf_counter() - started
    successful = sorted(sample['seconds'] for sample in samples if sample['valid'])
    return {
        'throughput_per_second': count / elapsed,
        'success_throughput_per_second': len(successful) / elapsed,
        'error_rate': (count - len(successful)) / count,
        'success_p95_seconds': successful[math.ceil(.95 * len(successful)) - 1] if successful else None,
        'samples': samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--environment', required=True)
    parser.add_argument('--task', type=uuid.UUID, required=True)
    parser.add_argument('--material', type=uuid.UUID, required=True)
    parser.add_argument('--query', required=True)
    parser.add_argument('--requests', type=int, default=20)
    parser.add_argument('--concurrency', type=int, default=4)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.concurrency <= args.requests <= 200 or args.concurrency > 20:
        parser.error('require 1 <= concurrency <= requests <= 200, with at most 20 concurrent requests')
    if args.output.exists():
        parser.error('refusing to overwrite evidence')
    base = 'http://127.0.0.1:8000'
    actors = json.loads(args.credentials.read_text(encoding='utf-8'))['actors']
    status, login = send(base, 'POST', '/api/v1/auth/login', {'Content-Type': 'application/json'},
                         json.dumps(actors['adminA']).encode())
    if status != 200:
        raise SystemExit('fixture login failed')
    auth = {'Authorization': 'Bearer ' + login['access_token']}
    content = b'LabMate fictional acceptance benchmark.'
    boundary = uuid.uuid4().hex
    multipart = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="benchmark.txt"\r\n'
        f'Content-Type: text/plain\r\n\r\n'
    ).encode() + content + f'\r\n--{boundary}--\r\n'.encode()

    def submit():
        status, body = send(base, 'POST', '/api/v1/materials', {
            **auth, 'Idempotency-Key': str(uuid.uuid4()),
            'Content-Type': 'multipart/form-data; boundary=' + boundary,
        }, multipart)
        return status, status == 202 and bool(body.get('task_id'))

    def query():
        status, body = send(base, 'GET', '/api/v1/tasks/' + str(args.task), auth)
        return status, status == 200 and body.get('status') == 'ready' and body.get('task_id') == str(args.task)

    def search():
        status, body = send(base, 'GET', '/api/v1/search?' + urlencode({'q': args.query}), auth)
        return status, status == 200 and any(item['material_id'] == str(args.material)
                                             for item in body.get('items', []))

    if not query()[1] or not search()[1]:
        raise SystemExit('ready task and expected search hit required')
    report = {
        'commit': args.commit, 'environment': args.environment, 'utc': datetime.now(timezone.utc).isoformat(),
        'parameters': {'requests_per_path': args.requests, 'concurrency': args.concurrency,
                       'upload_bytes': len(content), 'upload_sha256': hashlib.sha256(content).hexdigest(),
                       'task_id': str(args.task), 'material_id': str(args.material), 'query': args.query},
        'operations': {},
    }
    for name, operation in [('query', query), ('search', search), ('submit', submit)]:
        report['operations'][name] = measure(args.concurrency, args.requests, operation)
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
    return int(any(result['error_rate'] for result in report['operations'].values()))


if __name__ == '__main__':
    raise SystemExit(main())
