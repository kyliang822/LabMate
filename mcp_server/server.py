"""Internal LabMate Streamable HTTP MCP server."""
import hmac
import logging
import os
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from uuid import uuid4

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
from mcp_server.tools import OUTPUTS, TOOLS, invoke

logger = logging.getLogger(__name__)
context = ContextVar('mcp_request')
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
    actor, proof, request_id = context.get()
    started = time.monotonic()
    try:
        if name not in TOOLS:
            return result('denied', 'unknown_tool', request_id)
        payload = TOOLS[name][0].model_validate(arguments, extra='forbid')
    except ValidationError:
        return result('denied', 'invalid_parameters', request_id)
    try:
        with anyio.fail_after(10):
            data = await anyio.to_thread.run_sync(invoke, name, actor, payload, proof, request_id,
                                                  abandon_on_cancel=True)
        OUTPUTS[name].model_validate(data)
        reply = result('success', 'ok', request_id, data)
    except ValidationError:
        reply = result('dependency_error', 'invalid_tool_result', request_id)
    except HTTPException as exc:
        reply = result('denied', exc.detail, request_id)
    except (TimeoutError, psycopg.errors.LockNotAvailable, psycopg.errors.QueryCanceled):
        reply = result('dependency_error', 'tool_timeout', request_id)
    except psycopg.Error:
        reply = result('dependency_error', 'database_unavailable', request_id)
    logger.info('mcp_call request_id=%s code=%s duration_ms=%d', request_id,
                reply.structuredContent['code'], (time.monotonic() - started) * 1000)
    return reply


manager = StreamableHTTPSessionManager(
    app=server, json_response=True, stateless=True,
    security_settings=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=['mcp:8001', 'localhost:*', '127.0.0.1:*'], allowed_origins=[]),
)


async def gateway(scope, receive, send):
    headers = Headers(scope=scope)
    supplied = headers.get('x-labmate-service', '')
    configured = os.getenv('LABMATE_MCP_SERVICE_KEY', '')
    scheme, _, token = headers.get('authorization', '').partition(' ')
    if (len(configured) < 32 or not hmac.compare_digest(configured.encode(), supplied.encode())
            or scheme.lower() != 'bearer' or not token or len(token) > 8192):
        await JSONResponse({'code': 'unauthorized'}, status_code=401)(scope, receive, send)
        return
    policy = mcp_db_limits.set(True)
    try:
        try:
            actor = await anyio.to_thread.run_sync(identity, token)
        except HTTPException:
            await JSONResponse({'code': 'unauthorized'}, status_code=401)(scope, receive, send)
            return
        except psycopg.Error:
            await JSONResponse({'code': 'database_unavailable'}, status_code=503)(scope, receive, send)
            return
        request = context.set((actor, headers.get('x-labmate-approval'), uuid4()))
        try:
            await manager.handle_request(scope, receive, send)
        finally:
            context.reset(request)
    finally:
        mcp_db_limits.reset(policy)


@asynccontextmanager
async def lifespan(app):
    schemas = {tool.name: set(tool.inputSchema['properties']) for tool in await discovery()}
    if schemas != EXPECTED:
        raise RuntimeError('unexpected MCP discovery contract')
    async with manager.run():
        yield


async def health(request):
    ready = len(os.getenv('LABMATE_MCP_SERVICE_KEY', '')) >= 32
    return JSONResponse({'ready': ready}, status_code=200 if ready else 503)


# Mount at root to preserve the exact /mcp protocol URL and avoid HTTP redirects.
app = Starlette(routes=[Route('/health', health), Mount('/', app=gateway)], lifespan=lifespan)
