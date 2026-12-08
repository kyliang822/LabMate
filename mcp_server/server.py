"""Internal LabMate Streamable HTTP MCP server."""
import hmac
import logging
import os
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import UUID, uuid4

import anyio
import psycopg
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, Tool
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from backend.app.async_tasks.service import identity, mcp_db_limits
from mcp_server.tools import TOOLS, invoke

logger = logging.getLogger(__name__)
context = ContextVar('mcp_request')
audit_context = ContextVar('mcp_audit_context',default=(None,None))
server = Server('LabMate')
EXPECTED = {'query_devices': {'name', 'status', 'limit'},
            'query_availability': {'device_id', 'start_at', 'end_at'},
            'create_reservation': {'draft_id', 'idempotency_key'},
            'cancel_reservation': {'draft_id', 'idempotency_key'},
            'create_work_order': {'draft_id', 'idempotency_key'},
            'query_work_order_status': {'work_order_id'}}


@server.list_tools()
async def discovery():
    return [Tool(name=name, description=description, inputSchema=model.model_json_schema())
            for name, (model, description) in TOOLS.items()]


def result(status, code, request_id, data=None):
    return CallToolResult(isError=status != 'success',
                          content=[TextContent(type='text', text=code)],
                          structuredContent={'status': status, 'code': code, 'request_id': str(request_id),
                                             **({'data': jsonable_encoder(data)} if data is not None else {})})


@server.call_tool(validate_input=False)
async def call(name, arguments):
    from backend.app.engineering_store import audit
    actor, proof, request_id = context.get()
    skill_id, round_number=audit_context.get()
    started = time.monotonic()
    reply=None
    try:
        if name not in TOOLS:
            reply=result('denied','unknown_tool',request_id)
            return reply
        payload = TOOLS[name][0].model_validate(arguments, extra='forbid')
        with anyio.fail_after(10):
            data = await anyio.to_thread.run_sync(invoke, name, actor, payload, proof, request_id,
                                                  abandon_on_cancel=True)
        reply = result('success', 'ok', request_id, data)
    except ValidationError:
        reply = result('denied', 'invalid_parameters', request_id)
    except HTTPException as exc:
        reply = result('denied', exc.detail, request_id)
    except (TimeoutError, psycopg.errors.LockNotAvailable, psycopg.errors.QueryCanceled):
        reply = result('dependency_error', 'tool_timeout', request_id)
    except psycopg.Error:
        reply = result('dependency_error', 'database_unavailable', request_id)
    finally:
        with anyio.CancelScope(shield=True):
            try:
                await anyio.to_thread.run_sync(lambda:audit(actor,'mcp.server_call',name,
                    reply.structuredContent['status'] if reply else 'interrupted',request_id,
                    skill=skill_id,duration=(time.monotonic()-started)*1000,
                    round_number=round_number,usage={'model_calls':0,'tool_attempts':1}))
            except psycopg.Error:
                logger.warning('mcp_audit_unavailable request_id=%s actor_id=%s tool=%s',request_id,actor['id'],name)
    logger.info('mcp_call request_id=%s code=%s duration_ms=%d', request_id,
                reply.structuredContent['code'], (time.monotonic() - started) * 1000)
    return reply


def session_manager():
    return StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=True,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=['mcp:8001', 'localhost:*', '127.0.0.1:*'], allowed_origins=[]),
    )


async def authentication_failure(scope,receive,send):
    from backend.app.engineering_store import audit
    request_id=uuid4()
    with anyio.CancelScope(shield=True):
        try:
            await anyio.to_thread.run_sync(lambda:audit({},'mcp.authentication','gateway','denied',request_id))
        except (psycopg.Error,KeyError):
            logger.warning('mcp_auth_audit_unavailable request_id=%s result=denied',request_id)
    await JSONResponse({'code':'unauthorized'},status_code=401)(scope,receive,send)


async def gateway(scope, receive, send):
    headers = Headers(scope=scope)
    supplied = headers.get('x-labmate-service', '')
    configured = os.getenv('LABMATE_MCP_SERVICE_KEY', '')
    scheme, _, token = headers.get('authorization', '').partition(' ')
    if (len(configured) < 32 or not hmac.compare_digest(configured.encode(), supplied.encode())
            or scheme.lower() != 'bearer' or not token or len(token) > 8192):
        await authentication_failure(scope,receive,send)
        return
    policy = mcp_db_limits.set(True)
    try:
        try:
            actor = await anyio.to_thread.run_sync(identity, token)
        except HTTPException:
            await authentication_failure(scope,receive,send)
            return
        except psycopg.Error:
            await JSONResponse({'code': 'database_unavailable'}, status_code=503)(scope, receive, send)
            return
        try:
            request_id = UUID(headers.get('x-labmate-request-id',''))
        except ValueError:
            request_id = uuid4()
        try:
            skill_id=str(UUID(headers.get('x-labmate-skill-id','')))
        except ValueError:
            skill_id=None
        try:
            round_number=int(headers.get('x-labmate-round',''))
            if not 0<=round_number<=8:
                round_number=None
        except ValueError:
            round_number=None
        trace=audit_context.set((skill_id,round_number))
        request = context.set((actor, headers.get('x-labmate-approval'), request_id))
        try:
            await scope['app'].state.mcp_manager.handle_request(scope, receive, send)
        finally:
            context.reset(request)
            audit_context.reset(trace)
    finally:
        mcp_db_limits.reset(policy)


@asynccontextmanager
async def lifespan(app):
    schemas = {tool.name: set(tool.inputSchema['properties']) for tool in await discovery()}
    if schemas != EXPECTED:
        raise RuntimeError('unexpected MCP discovery contract')
    app.state.mcp_manager = session_manager()
    async with app.state.mcp_manager.run():
        yield


async def health(request):
    ready = len(os.getenv('LABMATE_MCP_SERVICE_KEY', '')) >= 32
    return JSONResponse({'ready': ready}, status_code=200 if ready else 503)


# Mount at root to preserve the exact /mcp protocol URL and avoid HTTP redirects.
app = Starlette(routes=[Route('/health', health), Mount('/', app=gateway)], lifespan=lifespan)
