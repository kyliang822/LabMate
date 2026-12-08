"""Real HTTP permission probes with SQL business-side-effect checks. No credential output."""
import argparse
import json
import uuid
from pathlib import Path
from urllib import request, error
from backend.app.async_tasks.service import connect

TABLES=('devices','materials','material_versions','material_chunks','async_tasks','task_outbox',
        'reservations','reservation_drafts','work_orders','tutor_agents','managed_skills')


def counts():
    with connect() as db:
        return {t:db.execute(f'SELECT count(*) AS n FROM {t}').fetchone()['n'] for t in TABLES}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--credentials',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--base-url',default='http://localhost:8000')
    args=p.parse_args()
    if args.output.exists():
        p.error('Output must be unused')
    actors=json.loads(args.credentials.read_text())['actors']
    tokens={}
    results=[]
    opener=request.build_opener(request.ProxyHandler({}))
    def send(method,path,who=None,body=None):
        headers={'Content-Type':'application/json','Idempotency-Key':uuid.uuid4().hex}
        if who:
            headers['Authorization']='Bearer '+tokens[who]
        req=request.Request(args.base_url+'/api/v1'+path,method=method,headers=headers,
                            data=json.dumps(body).encode() if body is not None else None)
        try:
            response=opener.open(req,timeout=15)
        except error.HTTPError as e:
            response=e
        with response:
            data=response.read()
            try:
                data=json.loads(data)
            except (ValueError,UnicodeError):
                data={'bytes':len(data)}
            return response.status,data
    def check(name,actual,expected):
        results.append({'check':name,'actual':actual,'expected':expected,'passed':actual==expected})
    try:
        identities={}
        for name in ('adminA','adminB','userA1','userA2','userB1'):
            status,data=send('POST','/auth/login',body=actors[name])
            check(name+' login',status,200)
            if status!=200:
                raise RuntimeError('Login rejected for '+name)
            tokens[name]=data['access_token']
            status,identities[name]=send('GET','/auth/me',name)
            check(name+' identity',status,200)
        check('A accounts share laboratory',len({identities[n]['lab_id'] for n in ('adminA','userA1','userA2')}),1)
        check('B accounts share laboratory',identities['adminB']['lab_id']==identities['userB1']['lab_id'],True)
        check('laboratories differ',identities['adminA']['lab_id']!=identities['adminB']['lab_id'],True)
        for name in identities:
            check(name+' trusted role',identities[name]['role'],'admin' if name.startswith('admin') else 'user')
        before=counts()
        for path in ('/devices','/materials','/tasks','/agents','/audit'):
            check('anonymous '+path,send('GET',path)[0],401)
        device=send('GET','/devices?limit=100','adminA')[1]['items'][0]['device_id']
        materials=send('GET','/materials?limit=100','adminA')[1]['items']
        material=next(m for m in materials if m['ready'])
        original=f"/materials/{material['material_id']}/versions/{material['version']}/original"
        check('A authorized original',send('GET',original,'userA1')[0],200)
        for name in ('adminB','userB1'):
            denied=send('GET','/devices/'+device,name)
            missing=send('GET','/devices/'+str(uuid.uuid4()),name)
            check(name+' cross-lab device',denied[0],404)
            check(name+' indistinguishable resource',denied[1].get('code'),missing[1].get('code'))
            check(name+' cross-lab original',send('GET',original,name)[0],404)
            visible=send('GET','/materials?limit=100',name)[1]['items']
            check(name+' no A material in list',any(m['material_id']==material['material_id'] for m in visible),False)
        for name in ('userA1','userA2','userB1'):
            check(name+' cannot create device',send('POST','/devices',name,{'name':'permission probe must not create'})[0],403)
            check(name+' cannot create agent',send('POST','/agents',name,{'name':'permission probe must not create'})[0],403)
            check(name+' cannot change skills',send('POST','/skills',name,{'source':'名称：拒绝测试\n适用条件：测试\n启用：是\n工具：\n\n拒绝写入。'})[0],403)
        # Existing resources only: no fixture business data is inserted into the daily DB.
        task=send('GET','/tasks?limit=100','adminA')[1]['items'][0]['task_id']
        check('task owner access',send('GET','/tasks/'+task,'adminA')[0],200)
        for name in ('userA1','userA2','adminB','userB1'):
            check(name+' cannot read adminA task',send('GET','/tasks/'+task,name)[0],404)
        conversation=send('GET','/conversations','adminA')[1]['items'][0]['conversation_id']
        check('conversation owner access',send('GET','/conversations/'+conversation,'adminA')[0],200)
        for name in ('userA1','userA2','adminB','userB1'):
            check(name+' cannot read adminA conversation',send('GET','/conversations/'+conversation,name)[0],404)
        check('business rows unchanged',counts(),before)
    finally:
        for name in tokens:
            send('POST','/auth/logout',name)
    report={'checks':results,'passed':all(r['passed'] for r in results),
            'scope':'existing demo resources, HTTP authorization and SQL business row counts; auth/audit writes expected',
            'credentials_recorded':False}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(f"{sum(r['passed'] for r in results)}/{len(results)} permission checks passed; credentials omitted")
    return int(not report['passed'])


if __name__=='__main__':
    raise SystemExit(main())
