"""Real isolated Redis/process acceptance for lesson 8. Never loads business .env."""
import argparse
import hashlib
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx
from celery import Celery
from backend.app.async_tasks.service import connect
from scripts.migrate import main as migrate


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        parser.error('output must be unused')
    dsn=os.environ.get('COURSE_TEST_DATABASE_URL','')
    if not dsn:
        parser.error('COURSE_TEST_DATABASE_URL must name an isolated test DB')
    os.environ['DATABASE_URL']=dsn
    with connect() as db:
        name=db.execute('SELECT current_database() AS name').fetchone()['name']
        if '_test' not in name or name=='labmate':
            parser.error('isolated test DB required')
    migrate()
    lab,user=uuid4(),uuid4()
    token=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute('INSERT INTO labs VALUES (%s,%s)',(lab,'course async fictional'))
        db.execute("INSERT INTO app_users(id,lab_id,role) VALUES (%s,%s,'admin')",(user,lab))
        db.execute("INSERT INTO access_tokens VALUES (%s,%s,now()+interval '1 hour')",(hashlib.sha256(token.encode()).hexdigest(),user))
    container='labmate-course-'+uuid4().hex[:12]
    children=[]
    results={}
    try:
        subprocess.run(['docker','run','-d','--rm','--name',container,'-p','127.0.0.1::6379','redis:7-alpine'],check=True,capture_output=True)
        address=subprocess.check_output(['docker','port',container,'6379/tcp'],text=True).strip()
        broker='redis://'+address+'/0'
        env={**os.environ,'CELERY_BROKER_URL':broker}
        with tempfile.TemporaryDirectory(prefix='labmate-course-async-') as tmp:
            env['UPLOAD_DIR']=str(Path(tmp)/'uploads')
            log=open(Path(tmp)/'processes.log','w')
            def start(module,extra=None):
                child=subprocess.Popen([sys.executable,'-m',module,*(extra or [])],env=env,stdout=log,stderr=log)
                children.append(child)
                return child
            def stop(child):
                child.terminate()
                try:
                    child.wait(8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            api_port=port()
            start('uvicorn',['backend.app.main:app','--host','127.0.0.1','--port',str(api_port),'--log-level','warning'])
            publisher=start('backend.app.async_tasks.publisher')
            worker=start('tests.support.course_worker')
            with httpx.Client(base_url=f'http://127.0.0.1:{api_port}',headers={'Authorization':'Bearer '+token},trust_env=False,timeout=10) as client:
                until=time.monotonic()+20
                while True:
                    try:
                        if client.get('/health/ready').status_code==200:
                            break
                    except httpx.HTTPError:
                        pass
                    if time.monotonic()>until:
                        raise RuntimeError('api_not_ready')
                    time.sleep(.1)
                def upload(key):
                    began=time.perf_counter()
                    reply=client.post('/api/v1/materials',headers={'Idempotency-Key':key},files={'file':('fixture.txt',b'course calibration readiness fixture.','text/plain')})
                    elapsed=time.perf_counter()-began
                    assert reply.status_code==202 and set(reply.json())=={'task_id','status'}
                    return reply.json()['task_id'],elapsed
                def ready(identifier):
                    until=time.monotonic()+60
                    while time.monotonic()<until:
                        reply=client.get('/api/v1/tasks/'+identifier)
                        assert reply.status_code==200
                        if reply.json()['status']=='ready':
                            return reply.json()
                        if reply.json()['status']=='failed':
                            raise RuntimeError('fixture_task_failed')
                        time.sleep(.1)
                    raise RuntimeError('task_timeout')
                samples=[upload(uuid4().hex) for _ in range(20)]
                for identifier,_ in samples:
                    ready(identifier)
                with connect() as db:
                    processing=[float(r['seconds']) for r in db.execute('''SELECT extract(epoch FROM finished_at-started_at) AS seconds
                        FROM async_tasks WHERE user_id=%s AND status='ready' ''',(user,)).fetchall()]
                p95=sorted(x[1] for x in samples)[math.ceil(.95*20)-1]
                assert p95<min(processing)
                results['submission']={'count':20,'p95_seconds':p95,'processing_min_seconds':min(processing),
                    'processing_seconds':processing,'response_contains_result':False,'samples_seconds':[x[1] for x in samples]}
                stop(worker)
                key=uuid4().hex
                identifier,_=upload(key)
                time.sleep(1)
                before=client.get('/api/v1/tasks/'+identifier).json()
                assert before['status']=='queued'
                worker=start('tests.support.course_worker')
                after=ready(identifier)
                results['stop_resume']={'same_task':True,'before':before['status'],'after':after['status']}
                replay,_=upload(key)
                assert replay==identifier
                previous_attempts=after['attempts']
                celery=Celery('course-redelivery',broker=broker)
                celery.send_task('labmate.process_material',args=[identifier],task_id=identifier,queue='materials',retry=False,ignore_result=True)
                until=time.monotonic()+20
                while time.monotonic()<until:
                    state=client.get('/api/v1/tasks/'+identifier).json()
                    if state['attempts']>previous_attempts:
                        break
                    time.sleep(.1)
                assert state['status']=='ready' and state['attempts']>previous_attempts
                with connect() as db:
                    chunks=db.execute('SELECT count(*) AS n FROM material_chunks WHERE version_id=%s',(state['version_id'],)).fetchone()['n']
                    audit=db.execute("SELECT count(*) AS n FROM task_audit WHERE task_id=%s AND action='material.ready'",(identifier,)).fetchone()['n']
                    dead=db.execute('SELECT count(*) AS n FROM task_dead_letters WHERE task_id IN (SELECT id FROM async_tasks WHERE user_id=%s)',(user,)).fetchone()['n']
                assert chunks==1 and audit==1
                results['duplicate']={'same_task_id':True,'chunks':chunks,'ready_audit':audit,'attempts_before':previous_attempts,'attempts_after':state['attempts']}
                results['observation']={'dead_letters':dead,'consumer':'real Celery solo','broker':'real isolated Redis',
                    'embedding':'deterministic test substitute with 300ms delay; no live provider'}
            for child in reversed(children):
                if child.poll() is None:
                    stop(child)
            log.close()
            assert publisher.returncode is not None
        args.output.write_text(json.dumps({'passed':True,'results':results},ensure_ascii=False,indent=2),encoding='utf-8')
        print('Lesson8 three criteria: PASS; evidence saved without credentials.')
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        subprocess.run(['docker','stop',container],capture_output=True)
        with connect() as db:
            db.execute('DELETE FROM engineering_audit WHERE lab_id=%s',(lab,))
            db.execute('UPDATE materials SET current_version_id=NULL WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM material_chunks WHERE version_id IN (SELECT id FROM material_versions WHERE lab_id=%s)',(lab,))
            for table in ['task_commands','task_dead_letters','task_audit','task_outbox']:
                db.execute(f'DELETE FROM {table} WHERE task_id IN (SELECT id FROM async_tasks WHERE lab_id=%s)',(lab,))
            db.execute('DELETE FROM async_tasks WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM material_versions WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM materials WHERE lab_id=%s',(lab,))
            db.execute('DELETE FROM access_tokens WHERE user_id=%s',(user,))
            db.execute('DELETE FROM app_users WHERE id=%s',(user,))
            db.execute('DELETE FROM labs WHERE id=%s',(lab,))


if __name__=='__main__':
    main()
