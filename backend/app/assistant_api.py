"""Authenticated draft-only assistant. Confirmation stays in the trusted UI."""
from functools import partial
from uuid import UUID

from ai_service.agent import mcp_client
from backend.app.schemas.reservation import ConfirmationInput, ReservationInput
from backend.app.async_tasks.service import connect

import anyio
from fastapi import APIRouter, Depends, HTTPException, Response, Request

from ai_service.agent.assistant import DraftRequest, SKILLS, VERSION, extract
from backend.app import device_resolution, qa_provider, qa_repository
from backend.app.api.reservations import Key
from backend.app.qa_api import DANGER, INJECTION, normalized
from backend.app.services import action_drafts, reservation_service, work_order_service


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1/assistant', tags=['assistant'])

    @router.post('/resolve-device')
    async def resolve_device(payload: device_resolution.DeviceReference, actor=Depends(authenticated)):
        return await device_resolution.resolve(actor, payload)

    @router.get('/skills')
    def skills(actor=Depends(authenticated)):
        return SKILLS

    @router.post('/drafts')
    async def draft(payload: DraftRequest, key: Key, response: Response, request: Request, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        # Authorize the chosen device before sending any user text to a model.
        await anyio.to_thread.run_sync(qa_repository.authorize_device, actor, payload.device_id)
        text = normalized(payload.text)
        if INJECTION.search(text):
            raise HTTPException(422, 'unsafe_input')
        if DANGER.search(text) and payload.operation == 'reservation':
            raise HTTPException(422, 'contact_administrator')
        try:
            with anyio.fail_after(30):
                values = await extract(payload)
        except TimeoutError:
            raise HTTPException(503, 'model_timeout') from None
        except qa_provider.ModelFailure:
            raise HTTPException(503, 'model_unavailable') from None
        if values is None:
            return {'status': 'needs_information', 'version': VERSION,
                    'message': ('请补充预约日期、开始和结束时间（北京时间）。' if payload.operation == 'reservation'
                                else '请补充故障现象与已做排查；未做排查请明确说明。' if payload.operation == 'repair'
                                else '请描述一个具体需求：预约请写明日期和起止时间，报修请说明故障现象及已做排查。')}
        is_booking = isinstance(values, ReservationInput)
        if is_booking and DANGER.search(text):
            raise HTTPException(422, 'contact_administrator')
        if is_booking and mcp_client.enabled():
            available = await mcp_client.call('query_availability', values.model_dump(mode='json'),
                                              request.headers['authorization'])
            if not isinstance(available, dict) or type(available.get('available')) is not bool:
                raise HTTPException(503, 'invalid_tool_output')
            if not available['available']:
                raise HTTPException(409, 'reservation_overlap_or_unavailable')
        operation = 'create' if is_booking else 'work_order'
        preview = partial(reservation_service.draft_preview, operation='create') if operation == 'create' else work_order_service.preview
        result = await anyio.to_thread.run_sync(action_drafts.prepare, actor, operation,
                                               values.model_dump(mode='json'), key, preview)
        return {'status': 'draft', 'version': VERSION, 'draft': result}

    @router.post('/drafts/{draft_id}/confirm')
    async def confirm(draft_id: UUID, payload: ConfirmationInput, key: Key, request: Request,
                      actor=Depends(authenticated)):
        if not mcp_client.enabled():
            return await anyio.to_thread.run_sync(action_drafts.confirm, actor, draft_id,
                payload.confirmation_token, key, request.state.request_id,
                {'create': reservation_service.apply_draft, 'cancel': reservation_service.apply_draft,
                 'work_order': work_order_service.apply_draft})
        def authorize():
            with connect() as db:
                row = db.execute('''SELECT operation FROM reservation_drafts
                    WHERE id=%s AND lab_id=%s AND user_id=%s''',
                    (draft_id,actor['lab_id'],actor['id'])).fetchone()
                if not row:
                    raise HTTPException(404, 'not_found')
            return row['operation']
        operation = await anyio.to_thread.run_sync(authorize)
        # Validate the browser's preview proof on the trusted host, never in model text.
        # On a timeout-after-commit, approve_mcp permits an already-consumed draft only
        # for producing the same bound credential; the command key decides replay.
        approval = await anyio.to_thread.run_sync(action_drafts.approve_mcp,
                                                   actor, draft_id, payload.confirmation_token, True)
        tool = {'create':'create_reservation','cancel':'cancel_reservation','work_order':'create_work_order'}[operation]
        await mcp_client.call(tool, {'draft_id':str(draft_id),'idempotency_key':key},
                                     request.headers['authorization'], approval['approval'])
        def verified_result():
            with connect() as db:
                command = db.execute('''SELECT result,payload_hash FROM reservation_commands
                    WHERE lab_id=%s AND user_id=%s AND operation='confirm' AND idempotency_key=%s''',
                    (actor['lab_id'],actor['id'],key)).fetchone()
            if not command or command['payload_hash'] != action_drafts.digest([str(draft_id),payload.confirmation_token]):
                raise HTTPException(503, 'unverified_tool_result')
            # Never trust a tool's success claim without the atomic business command.
            return command['result']
        return await anyio.to_thread.run_sync(verified_result)

    return router
