"""Collect bounded readiness, queue and skill observations from an isolated stack."""
import argparse
import html
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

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


def notify(target, token, revision, row):
    endpoint = urlsplit(target)
    if endpoint.scheme != 'https' and not (endpoint.scheme == 'http'
                                            and endpoint.hostname in {'127.0.0.1', 'localhost'}):
        raise ValueError('HTTPS is required outside loopback')
    if not endpoint.hostname or endpoint.username or endpoint.password or endpoint.fragment:
        raise ValueError('invalid alert destination')
    headers = {'Authorization': 'Bearer ' + token} if token else {}
    payload = {'commit': revision, 'utc': row['utc'], 'event': row['notification'], 'ready': row['ready']}
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        return client.post(target, json=payload, headers=headers).is_success


def dashboard(rows):
    def table(title, columns, values):
        head = ''.join(f'<th>{html.escape(label)}</th>' for label in columns)
        body = ''.join('<tr>' + ''.join(f'<td>{html.escape(str(item))}</td>' for item in row) + '</tr>'
                       for row in values)
        return f'<h2>{title}</h2><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'

    calls, errors, operations, recent = [], [], [], []
    observed_skills = {item['skill_id'] for row in rows for item in row['skills']}
    coverage = [
        ('设备使用指导', '资料查询子技能已有流量' if 'material-guide' in observed_skills else '本窗口无资料查询调用'),
        ('故障分步排查', '尚无可核验的独立技能运行数据'),
        ('报修信息整理', '尚无可核验的独立技能运行数据'),
    ]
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
            + table('三项技能覆盖状态', ('技能', '观测信号'), coverage)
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
    delivery_failed = False
    target = os.getenv('LABMATE_ALERT_WEBHOOK_URL')
    token = os.getenv('LABMATE_ALERT_WEBHOOK_TOKEN')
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
            if row.get('notification') and target:
                try:
                    delivered = notify(target, token, args.commit, row)
                except (httpx.HTTPError, ValueError):
                    delivered = False
                row['webhook_delivered'] = delivered
                delivery_failed |= not delivered
            rows.append(row)
            output.write(json.dumps({'commit': args.commit, **row}) + '\n')
            output.flush()
            if row.get('notification'):
                print(row['notification'], flush=True)
            if index + 1 < args.samples:
                time.sleep(1)
    with args.output.with_suffix('.html').open('x', encoding='utf-8') as output:
        output.write(dashboard(rows))
    return int(delivery_failed)


if __name__ == '__main__':
    raise SystemExit(main())
