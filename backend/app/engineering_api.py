from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.app import engineering_store as store
from backend.app.api.reservations import Key
from backend.app.async_tasks.service import connect


class Agent(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name: str=Field(min_length=1,max_length=64)
    role_prompt: str=Field(default='',max_length=2000)
    enabled: bool=True
    skill_ids: list[UUID]=Field(default_factory=list,max_length=30)
    material_ids: list[UUID]=Field(default_factory=list,max_length=100)


class AgentUpdate(Agent):
    version: int=Field(ge=1,strict=True)


class Skill(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source: str=Field(min_length=1,max_length=8000)


class SkillUpdate(Skill):
    version: int=Field(ge=1,strict=True)


class Server(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name: str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    url: str=Field(max_length=300)
    secret_env: str=Field(default='LABMATE_MCP_SERVICE_KEY',max_length=100)


class ServerUpdate(Server):
    version: int=Field(ge=1,strict=True)


def create_router(authenticated):
    router=APIRouter(prefix='/api/v1',tags=['managed engineering'])

    def write(actor,kind,identifier,body,request,key):
        result=store.create_or_update(actor,kind,identifier,body.model_dump(mode='json'),key)
        store.audit(actor,'config.'+kind,result['id'],'success',request.state.request_id,usage={'version':result['version']})
        return result

    @router.get('/agents')
    def agents(actor=Depends(authenticated)):
        return {'items':store.listing(actor,'agents')}

    @router.get('/agents/{identifier}')
    def agent(identifier: UUID,actor=Depends(authenticated)):
        with connect() as db:
            row=store.public(store.get(db,'tutor_agents',actor,identifier))
            row['skill_ids']=[r['skill_id'] for r in db.execute('SELECT skill_id FROM agent_skills WHERE agent_id=%s',(identifier,))]
            row['material_ids']=[r['material_id'] for r in db.execute('SELECT material_id FROM agent_materials WHERE agent_id=%s',(identifier,))]
            return row

    @router.post('/agents',status_code=201)
    def create_agent(body: Agent,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'agents',None,body,request,key)

    @router.put('/agents/{identifier}')
    def update_agent(identifier: UUID,body: AgentUpdate,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'agents',identifier,body,request,key)

    @router.get('/skills')
    def skills(actor=Depends(authenticated)):
        return {'items':store.listing(actor,'skills')}

    @router.get('/skills/{identifier}')
    def skill(identifier: UUID,actor=Depends(authenticated)):
        with connect() as db:
            return store.public(store.get(db,'managed_skills',actor,identifier))

    @router.post('/skills',status_code=201)
    def create_skill(body: Skill,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'skills',None,body,request,key)

    @router.put('/skills/{identifier}')
    def update_skill(identifier: UUID,body: SkillUpdate,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'skills',identifier,body,request,key)

    @router.delete('/skills/{identifier}')
    def delete_skill(identifier: UUID,request: Request,actor=Depends(authenticated)):
        store.admin(actor)
        with connect() as db:
            store.get(db,'managed_skills',actor,identifier,True)
            db.execute('DELETE FROM agent_skills WHERE skill_id=%s AND lab_id=%s',(identifier,actor['lab_id']))
            db.execute('DELETE FROM managed_skills WHERE id=%s AND lab_id=%s',(identifier,actor['lab_id']))
        store.audit(actor,'skill.delete',identifier,'success',request.state.request_id)
        return {'status':'deleted'}

    @router.get('/mcp/servers')
    def servers(actor=Depends(authenticated)):
        store.admin(actor)
        return {'items':store.listing(actor,'servers')}

    @router.post('/mcp/servers',status_code=201)
    def create_server(body: Server,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'servers',None,body,request,key)

    @router.put('/mcp/servers/{identifier}')
    def update_server(identifier: UUID,body: ServerUpdate,key: Key,request: Request,actor=Depends(authenticated)):
        return write(actor,'servers',identifier,body,request,key)

    @router.get('/mcp/servers/{identifier}')
    def server(identifier: UUID,actor=Depends(authenticated)):
        store.admin(actor)
        with connect() as db:
            row=store.public(store.get(db,'mcp_servers',actor,identifier))
            row['tools']=db.execute('SELECT name,description,input_schema FROM discovered_tools WHERE server_id=%s ORDER BY name',(identifier,)).fetchall()
            return row

    @router.post('/mcp/servers/{identifier}/connect')
    async def connection(identifier: UUID,request: Request,actor=Depends(authenticated)):
        from ai_service.agent.registered_mcp import discover
        store.admin(actor)
        return await discover(actor,identifier,request.headers['authorization'],request.state.request_id)

    @router.post('/mcp/servers/{identifier}/disconnect')
    def disconnect(identifier: UUID,request: Request,actor=Depends(authenticated)):
        store.admin(actor)
        with connect() as db:
            store.get(db,'mcp_servers',actor,identifier,True)
            db.execute('DELETE FROM discovered_tools WHERE server_id=%s',(identifier,))
            db.execute('UPDATE mcp_servers SET connected=false,version=version+1 WHERE id=%s',(identifier,))
        store.audit(actor,'mcp.disconnect',identifier,'success',request.state.request_id)
        return {'status':'disconnected'}

    @router.delete('/mcp/servers/{identifier}')
    def delete_server(identifier: UUID,request: Request,actor=Depends(authenticated)):
        store.admin(actor)
        with connect() as db:
            store.get(db,'mcp_servers',actor,identifier,True)
            db.execute('DELETE FROM discovered_tools WHERE server_id=%s',(identifier,))
            db.execute('DELETE FROM mcp_servers WHERE id=%s',(identifier,))
        store.audit(actor,'mcp.delete',identifier,'success',request.state.request_id)
        return {'status':'deleted'}

    @router.get('/audit')
    def audit(action: str=Query('',max_length=100),skill_id: str=Query('',max_length=100),
              since: AwareDatetime | None = None, until: AwareDatetime | None = None, limit: int=Query(30,ge=1,le=100),actor=Depends(authenticated)):
        with connect() as db:
            rows=db.execute('''SELECT * FROM engineering_audit WHERE lab_id=%s AND actor_id=%s
                AND (%s='' OR action=%s) AND (%s='' OR skill_id=%s)
                AND (%s::timestamptz IS NULL OR occurred_at>=%s) AND (%s::timestamptz IS NULL OR occurred_at<=%s)
                ORDER BY occurred_at DESC,id DESC LIMIT %s''',
                (actor['lab_id'],actor['id'],action,action,skill_id,skill_id,since,since,until,until,limit)).fetchall()
        return {'items':rows}

    return router
