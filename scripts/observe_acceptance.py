"""Collect bounded readiness, queue and skill observations from an isolated stack."""
import argparse
import html
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.app.async_tasks.service import connect
from scripts.permission_probe import send


def sample(url):
    started = time.monotonic()
    try:
        status, body = send(url, 'GET', '/health/ready')
        ready = status == 200 and body.get('status') == 'ready'
    except (OSError, ValueError):
        ready = False
    seconds = time.monotonic() - started
    with connect() as db:
        queue = db.execute("""
            SELECT count(*) AS depth FROM async_tasks WHERE status IN ('queued', 'processing')
        """).fetchone()['depth']
        skills = db.execute("""
            SELECT skill_id, count(*) AS calls,
                   count(*) FILTER (WHERE status = 'failed') AS errors
            FROM skill_runs WHERE created_at >= now() - interval '5 minutes'
            GROUP BY skill_id ORDER BY skill_id
        """).fetchall()
    return {'utc': datetime.now(timezone.utc).isoformat(), 'ready': ready,
            'readiness_seconds': seconds, 'queue_depth': queue, 'skills': skills}


def dashboard(rows):
    def table(title, columns, values):
        head = ''.join(f'<th>{html.escape(label)}</th>' for label in columns)
        body = ''.join('<tr>' + ''.join(f'<td>{html.escape(str(item))}</td>' for item in row) + '</tr>'
                       for row in values)
        return f'<h2>{title}</h2><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'

    calls, errors, operations, recent = [], [], [], []
    for row in rows:
        for skill in row['skills']:
            calls.append((row['utc'], skill['skill_id'], skill['calls']))
            errors.append((row['utc'], skill['skill_id'], f"{skill['errors'] / skill['calls']:.1%}"))
        if row['ready']:
            recent.append(row['readiness_seconds'])
        timings = sorted(recent[-20:])
        p95 = round(1000 * timings[math.ceil(.95 * len(timings)) - 1], 2) if timings else '—'
        operations.append((row['utc'], p95, row['queue_depth'], row['ready'], row.get('notification', '')))
    return ('<!doctype html><meta charset="utf-8"><title>LabMate observations</title>'
            '<style>body{font:16px system-ui;margin:2rem}td,th{padding:.4rem;border:1px solid #bbb}'
            'table{border-collapse:collapse}</style><h1>LabMate observations</h1>'
            + table('Skill calls in previous five minutes', ('UTC', 'Skill', 'Calls'), calls)
            + table('Skill error rate', ('UTC', 'Skill', 'Error rate'), errors)
            + table('Readiness latency and task queue',
                    ('UTC', 'Readiness P95 ms', 'Queue depth', 'Ready', 'Notification'), operations))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://api:8000')
    parser.add_argument('--commit', required=True)
    parser.add_argument('--samples', type=int, default=18, choices=range(3, 121), metavar='3–120')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    broken, firing = 0, False
    rows = []
    with args.output.open('x', encoding='utf-8') as output:
        for index in range(args.samples):
            row = sample(args.url)
            broken = 0 if row['ready'] else broken + 1
            if broken >= 3 and not firing:
                firing = True
                row['notification'] = 'API readiness firing'
            if row['ready'] and firing:
                firing = False
                row['notification'] = 'API readiness recovered'
            rows.append(row)
            output.write(json.dumps({'commit': args.commit, **row}) + '\n')
            output.flush()
            if row.get('notification'):
                print(row['notification'], flush=True)
            if index + 1 < args.samples:
                time.sleep(1)
    with args.output.with_suffix('.html').open('x', encoding='utf-8') as output:
        output.write(dashboard(rows))


if __name__ == '__main__':
    main()
