"""Managed configuration: all object reads/writes are scoped by trusted laboratory."""
import os
import re
from uuid import uuid4
from urllib.parse import urlsplit

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from backend.app.services.action_drafts import previous, remember, digest
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from backend.app.async_tasks.service import connect

READ_TOOLS = {'query_devices','query_availability','query_work_order_status'}


def admin(actor):
    if actor['role'] != 'admin':
        raise HTTPException(403,'forbidden')


def get(db, table, actor, identifier, lock=False):
    if table not in {'tutor_agents','managed_skills','mcp_servers'}:
        raise ValueError('invalid_table')
    row=db.execute(f'SELECT * FROM {table} WHERE id=%s AND lab_id=%s'+(' FOR UPDATE' if lock else ''),
                   (identifier,actor['lab_id'])).fetchone()
    if not row:
        raise HTTPException(404,'not_found')
    return row


def parse_skill(source):
    if not 1 <= len(source) <= 8000 or '\n\n' not in source:
        raise HTTPException(422,'invalid_skill_format')
    header,body=source.split('\n\n',1)
    aliases={'名称':'name','适用条件':'conditions','启用':'enabled','工具':'tools'}
    values={}
    for line in header.splitlines():
        parts=re.split('[:：]',line,maxsplit=1)
        if len(parts)!=2:
            raise HTTPException(422,'invalid_skill_field')
        name,value=parts[0].strip(),parts[1].strip()
        name=aliases.get(name,name)
        if name not in {'name','conditions','enabled','tools'} or name in values:
            raise HTTPException(422,'duplicate_or_unknown_skill_field')
        values[name]=value
    if set(values)!={'name','conditions','enabled','tools'} or not body.strip():
        raise HTTPException(422,'missing_skill_field')
    if not 1<=len(values['name'])<=64 or values['enabled'].lower() not in {'是','否','true','false'}:
        raise HTTPException(422,'invalid_skill_field')
    conditions=[v.strip() for v in re.split('[,，]',values['conditions']) if v.strip()]
    tools=[v.strip() for v in re.split('[,，]',values['tools']) if v.strip()]
    if not 1<=len(conditions)<=20 or any(len(v)>100 for v in conditions) or len(tools)>8:
        raise HTTPException(422,'invalid_skill_limits')
    if any(not re.fullmatch(r'[a-z_]+@[A-Za-z0-9_-]{1,64}',v) or v.split('@')[0] not in READ_TOOLS for v in tools):
        raise HTTPException(422,'unsupported_skill_tool')
    return {**values,'conditions':conditions,'tools':tools,'body':body.strip(),
            'enabled':values['enabled'].lower() in {'是','true'}}


def validate_server(url, secret_env):
    try:
        p=urlsplit(url)
        _=p.port
    except ValueError:
        raise HTTPException(422,'invalid_mcp_configuration') from None
    allowed=[v.strip() for v in os.getenv('MCP_ALLOWED_HOSTS','mcp,localhost,127.0.0.1').split(',')]
    approved={v.strip() for v in os.getenv('MCP_ALLOWED_URLS','http://mcp:8001/mcp').split(',') if v.strip()}
    if os.getenv('MCP_BASE_URL'):
        approved.add(os.environ['MCP_BASE_URL'])
    if (url not in approved or p.scheme not in {'http','https'} or (p.hostname not in {'mcp','localhost','127.0.0.1'} and p.scheme!='https') or p.hostname not in allowed or p.username or p.password
            or p.query or p.fragment or p.path!='/mcp'
            or not re.fullmatch(r'LABMATE_MCP_[A-Z0-9_]*KEY',secret_env)):
        raise HTTPException(422,'invalid_mcp_configuration')


def create_or_update(actor,kind,identifier,payload,key=None):
    admin(actor)
    table={'agents':'tutor_agents','skills':'managed_skills','servers':'mcp_servers'}[kind]
    if kind=='skills':
        parsed=parse_skill(payload['source'])
        payload={**payload,**{k:parsed[k] for k in ('name','conditions','enabled','tools','body')}}
    if kind=='servers':
        validate_server(payload['url'],payload['secret_env'])
    try:
        with connect() as db:
            fingerprint=digest([str(identifier),jsonable_encoder(payload)])
            if key:
                old=previous(db,actor,'engineering.'+kind,key,fingerprint)
                if old is not None:
                    return old
            if identifier:
                row=get(db,table,actor,identifier,True)
                if row['version']!=payload['version']:
                    raise HTTPException(409,'configuration_conflict')
            else:
                identifier=uuid4()
            fields={'agents':['name','role_prompt','enabled'],
                    'skills':['name','conditions','enabled','tools','body','source'],
                    'servers':['name','url','secret_env']}[kind]
            values=[Jsonb(payload[f]) if f in {'conditions','tools'} else payload[f] for f in fields]
            if kind=='skills':
                for ref in payload['tools']:
                    tool,server=ref.split('@')
                    found=db.execute('''SELECT 1 FROM mcp_servers s JOIN discovered_tools t ON t.server_id=s.id
                        WHERE s.lab_id=%s AND s.name=%s AND s.connected AND t.name=%s''',
                        (actor['lab_id'],server,tool)).fetchone()
                    if not found:
                        raise HTTPException(422,'tool_not_discovered')
            if 'version' in payload:
                db.execute(f"UPDATE {table} SET "+','.join(f'{f}=%s' for f in fields)+
                           ',version=version+1 WHERE id=%s',(*values,identifier))
            else:
                db.execute(f"INSERT INTO {table}(id,lab_id,"+','.join(fields)+') VALUES ('+
                           ','.join(['%s']*(len(fields)+2))+')',(identifier,actor['lab_id'],*values))
            if kind=='agents':
                for binding,binding_key,target in [('agent_skills','skill_id','managed_skills'),('agent_materials','material_id','materials')]:
                    ids=payload['skill_ids'] if binding_key=='skill_id' else payload['material_ids']
                    for item in ids:
                        if not db.execute(f'SELECT 1 FROM {target} WHERE id=%s AND lab_id=%s',(item,actor['lab_id'])).fetchone():
                            raise HTTPException(404,'not_found')
                    db.execute(f'DELETE FROM {binding} WHERE agent_id=%s',(identifier,))
                    for item in set(ids):
                        db.execute(f'INSERT INTO {binding}(agent_id,{binding_key},lab_id) VALUES (%s,%s,%s)',
                                   (identifier,item,actor['lab_id']))
            if kind=='servers':
                db.execute('UPDATE mcp_servers SET connected=false,error_code=NULL WHERE id=%s',(identifier,))
                db.execute('DELETE FROM discovered_tools WHERE server_id=%s',(identifier,))
            result=jsonable_encoder(public(get(db,table,actor,identifier)))
            if key:
                remember(db,actor,'engineering.'+kind,key,fingerprint,result)
            return result
    except UniqueViolation:
        raise HTTPException(409,'name_conflict') from None


def public(row):
    result=dict(row)
    if 'secret_env' in result:
        result['has_token']=bool(os.getenv(result.pop('secret_env')))
    return result


def listing(actor,kind):
    table={'agents':'tutor_agents','skills':'managed_skills','servers':'mcp_servers'}[kind]
    with connect() as db:
        extra=''
        if kind=='agents':
            extra=',(SELECT count(*) FROM agent_skills WHERE agent_id=tutor_agents.id) AS skill_count,(SELECT count(*) FROM agent_materials WHERE agent_id=tutor_agents.id) AS material_count'
        rows=db.execute(f'SELECT *{extra} FROM {table} WHERE lab_id=%s ORDER BY name,id LIMIT 100',(actor['lab_id'],)).fetchall()
    return [public(r) for r in rows]


def config(actor,conversation):
    with connect() as db:
        row=db.execute('''SELECT a.* FROM conversations c JOIN tutor_agents a ON a.id=c.agent_id
            WHERE c.id=%s AND c.lab_id=%s AND c.user_id=%s AND a.lab_id=c.lab_id''',
            (conversation,actor['lab_id'],actor['id'])).fetchone()
        if not row:
            return None
        skills=db.execute('''SELECT s.* FROM managed_skills s JOIN agent_skills b ON b.skill_id=s.id
            WHERE b.agent_id=%s AND s.lab_id=%s AND s.enabled ORDER BY s.id''',(row['id'],actor['lab_id'])).fetchall()
        materials=db.execute('SELECT material_id FROM agent_materials WHERE agent_id=%s AND lab_id=%s',
                             (row['id'],actor['lab_id'])).fetchall()
    return {**row,'skills':skills,'material_ids':[r['material_id'] for r in materials]}


def route(skills,question):
    scored=[(sum(term.lower() in question.lower() for term in s['conditions']),str(s['id']),s) for s in skills]
    scored.sort(key=lambda v:(-v[0],v[1]))
    return scored[0][2] if scored and scored[0][0]>0 else None


def evidence_diagnostic(actor, device, material_ids):
    if not material_ids:
        return 'no_bound_materials'
    with connect() as db:
        row=db.execute('''SELECT count(*) AS ready,
            count(*) FILTER(WHERE m.device_id IS NULL OR m.device_id=%s) AS scoped
            FROM materials m JOIN material_versions v ON v.id=m.current_version_id
            WHERE m.id=ANY(%s) AND m.lab_id=%s AND m.deleted_at IS NULL AND v.ready_at IS NOT NULL''',
            (device,material_ids,actor['lab_id'])).fetchone()
    if not row['ready']:
        return 'no_ready_materials'
    return 'device_scope_mismatch' if not row['scoped'] else 'no_matching_passages'


def audit(actor,action,target,result,request_id,*,skill=None,usage=None,duration=0,round_number=None):
    with connect() as db:
        db.execute('''INSERT INTO engineering_audit
            (id,lab_id,actor_id,action,target,result,skill_id,usage,duration_ms,request_id,round)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (uuid4(),actor.get('lab_id'),actor.get('id'),action,str(target)[:200],result[:80],
             str(skill) if skill else None,Jsonb(usage if usage is not None else {'model_calls':0,'tool_attempts':0}),max(0,int(duration)),request_id,round_number))


def evidence_current(actor,conversation,ids):
    with connect() as db:
        allowed=db.execute('''SELECT c.agent_id FROM conversations c JOIN app_users u ON u.id=c.user_id
            WHERE c.id=%s AND c.lab_id=%s AND c.user_id=%s AND u.lab_id=c.lab_id AND u.enabled''',
            (conversation,actor['lab_id'],actor['id'])).fetchone()
        if not allowed:
            return False
        if not ids:
            return True
        count=db.execute('''SELECT count(*) AS n FROM searchable_chunks s JOIN agent_materials b
            ON b.material_id=s.material_id AND b.lab_id=s.lab_id
            WHERE b.agent_id=%s AND s.lab_id=%s AND s.id=ANY(%s)''',
            (allowed['agent_id'],actor['lab_id'],ids)).fetchone()['n']
        return count==len(ids)
