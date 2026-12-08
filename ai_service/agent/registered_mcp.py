"""Persistent, tenant-scoped MCP discovery and bounded read-only host calls."""
import json
import os
import time
from contextlib import asynccontextmanager

import anyio
import httpx
from fastapi import HTTPException
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from psycopg.types.json import Jsonb

from backend.app import engineering_store as store
from backend.app.async_tasks.service import connect
from mcp_server.tools import TOOLS


def public_read_result(name, data):
    """Persist/display only known read fields, never arbitrary server metadata."""
    if not isinstance(data,dict):
        return None
    if name=='query_devices':
        items=data.get('items')
        if not isinstance(items,list) or len(items)>100 or any(not isinstance(i,dict) for i in items):
            return None
        fields=('device_id','name','model','location','state','available','version')
        return {'items':[{k:i[k] for k in fields if k in i} for i in items]}
    if name=='query_availability' and type(data.get('available')) is bool:
        return {k:data[k] for k in ('device_id','start_at','end_at','available') if k in data}
    if name=='query_work_order_status' and data.get('status') in {'pending','in_progress','resolved','closed'}:
        return {k:data[k] for k in ('work_order_id','device_id','device_name','status','version','created_at') if k in data}
    return None


@asynccontextmanager
async def session(server,bearer,request_id=None,skill_id=None,round_number=None):
    store.validate_server(server['url'],server['secret_env'])
    secret=os.getenv(server['secret_env'],'')
    if len(secret)<32:
        raise HTTPException(503,'mcp_secret_not_configured')
    async with httpx.AsyncClient(headers={'Authorization':bearer,'X-LabMate-Service':secret,
                                           **({'X-LabMate-Request-ID':str(request_id)} if request_id else {}),
                                           **({'X-LabMate-Skill-ID':str(skill_id)} if skill_id else {}),
                                           **({'X-LabMate-Round':str(round_number)} if round_number is not None else {})},
                                  timeout=10,trust_env=False,follow_redirects=False) as http:
        async with streamable_http_client(server['url'],http_client=http) as (read,write,_):
            async with ClientSession(read,write) as client:
                await client.initialize()
                yield client


def read_server(actor,identifier):
    with connect() as db:
        return store.get(db,'mcp_servers',actor,identifier)


async def discover(actor,identifier,bearer,request_id):
    server=await anyio.to_thread.run_sync(read_server,actor,identifier)
    result='failed'
    tools=[]
    try:
        with anyio.fail_after(12):
            async with session(server,bearer,request_id) as client:
                listing=await client.list_tools()
                if not listing.tools or len(listing.tools)>32:
                    raise ValueError('tool_limit')
                for tool in listing.tools:
                    if tool.name not in TOOLS or tool.inputSchema!=TOOLS[tool.name][0].model_json_schema():
                        raise ValueError('unsupported_schema')
                    tools.append(tool)
        result='connected'
    except Exception:
        tools=[]
    def save():
        with connect() as db:
            current=store.get(db,'mcp_servers',actor,identifier,True)
            if current['version']!=server['version']:
                raise HTTPException(409,'configuration_conflict')
            db.execute('DELETE FROM discovered_tools WHERE server_id=%s',(identifier,))
            for tool in tools:
                db.execute('INSERT INTO discovered_tools VALUES (%s,%s,%s,%s)',
                           (identifier,tool.name,tool.description[:1000],Jsonb(tool.inputSchema)))
            db.execute('UPDATE mcp_servers SET connected=%s,error_code=%s,version=version+1 WHERE id=%s',
                       (result=='connected',None if tools else 'connection_failed',identifier))
        store.audit(actor,'mcp.connect',identifier,result,request_id)
    await anyio.to_thread.run_sync(save)
    return {'status':result,'tool_count':len(tools),'error_code':None if tools else 'connection_failed'}


def candidates(actor,refs):
    found={}
    with connect() as db:
        for ref in refs[:8]:
            name,server_name=ref.split('@')
            if name not in store.READ_TOOLS:
                continue
            row=db.execute('''SELECT s.*,t.name AS tool_name,t.description,t.input_schema
                FROM mcp_servers s JOIN discovered_tools t ON t.server_id=s.id
                WHERE s.lab_id=%s AND s.name=%s AND s.connected AND t.name=%s''',
                (actor['lab_id'],server_name,name)).fetchone()
            if row:
                found['t'+str(len(found))]=row
    return found


async def invoke(actor,server,arguments,bearer,request_id,skill_id,round_number):
    started=time.monotonic()
    result='failed'
    try:
        current=await anyio.to_thread.run_sync(read_server,actor,server['id'])
        if not current['connected'] or current['version']!=server['version']:
            raise HTTPException(409,'server_disconnected')
        model=TOOLS[server['tool_name']][0].model_validate(arguments,extra='forbid')
        with anyio.fail_after(12):
            async with session(current,bearer,request_id,skill_id,round_number) as client:
                response=await client.call_tool(server['tool_name'],model.model_dump(mode='json'))
                envelope=response.structuredContent
        if not isinstance(envelope,dict) or len(json.dumps(envelope))>65536:
            raise HTTPException(503,'invalid_tool_output')
        if response.isError or envelope.get('status')!='success':
            result='denied'
            return {'status':'denied','message':'工具拒绝或依赖不可用，请核对参数与权限。'}
        data=public_read_result(server['tool_name'],envelope.get('data'))
        if data is None:
            result='denied'
            return {'status':'denied','message':'工具返回格式不正确。'}
        result='success'
        return {'status':'success','data':data}
    except Exception:
        result='denied'
        return {'status':'denied','message':'工具不可用或参数被拒绝。'}
    finally:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(lambda:store.audit(actor,'mcp.call',
                f"{server['id']}:{server['tool_name']}",result,request_id,skill=skill_id,
                duration=(time.monotonic()-started)*1000,round_number=round_number,usage={'model_calls':0,'tool_attempts':1}))
