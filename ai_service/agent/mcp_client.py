"""Bounded MCP host: user identity and approval never enter model context."""
import json
import os
from urllib.parse import urlsplit

import anyio
import httpx
from fastapi import HTTPException
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from mcp_server.tools import TOOLS


def enabled():
    return bool(os.getenv('MCP_BASE_URL'))


async def call(tool, arguments, bearer, approval=None):
    if tool not in TOOLS:
        raise HTTPException(422, 'unknown_tool')
    endpoint = os.getenv('MCP_BASE_URL', '')
    key = os.getenv('LABMATE_MCP_SERVICE_KEY', '')
    parsed = urlsplit(endpoint)
    if (parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment or len(key) < 32):
        raise HTTPException(503, 'mcp_not_configured')
    try:
        # The host calls one fixed tool. There is no model-controlled loop or write retry.
        with anyio.fail_after(12):
            headers = {'Authorization': bearer, 'X-LabMate-Service': key}
            if approval:
                headers['X-LabMate-Approval'] = approval
            async with httpx.AsyncClient(headers=headers, timeout=10, trust_env=False, follow_redirects=False) as http:
                async with streamable_http_client(endpoint, http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        discovered = await session.list_tools()
                        expected = {name: model.model_json_schema() for name, (model, _) in TOOLS.items()}
                        if {item.name: item.inputSchema for item in discovered.tools} != expected:
                            raise ValueError('discovery_mismatch')
                        reply = await session.call_tool(tool, arguments)
                        envelope = reply.structuredContent
                        if not isinstance(envelope, dict) or len(json.dumps(envelope)) > 262144:
                            raise ValueError('invalid_envelope')
    except HTTPException:
        raise
    except Exception:
        # Transport exceptions may contain URLs/headers; never return their text.
        raise HTTPException(503, 'mcp_unavailable') from None

    # Interpret business errors after transport context exit; SDK task groups can
    # otherwise wrap HTTPException in ExceptionGroup and turn a denial into 503.
    if reply.isError or envelope.get('status') != 'success':
        code = envelope.get('code')
        status = {'not_found':404,'invalid_parameters':422,'approval_required':403,
                  'invalid_confirmation':403,'draft_operation_mismatch':409,
                  'draft_expired_or_consumed':409,'reservation_overlap':409,
                  'device_unavailable':409,'idempotency_conflict':409,
                  'reservation_not_cancellable':409,'reservation_already_started':409}.get(code)
        if status:
            raise HTTPException(status, code)
        raise HTTPException(503, 'mcp_unavailable')
    if 'data' not in envelope:
        raise HTTPException(503, 'invalid_tool_output')
    return envelope['data']
