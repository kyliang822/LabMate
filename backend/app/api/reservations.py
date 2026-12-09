from functools import partial
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response

from backend.app.schemas.reservation import CancelInput, ConfirmationInput, ReservationInput
from pydantic import AwareDatetime
from backend.app.services import action_drafts, work_order_service
from backend.app.services import reservation_service as service

Key = Annotated[str, Header(alias='Idempotency-Key', min_length=1, max_length=128, pattern=r'^[!-~]+$')]
Limit = Annotated[int, Query(ge=1, le=100)]


def write(request, action, operation, *args):
    try:
        return operation(*args)
    except (HTTPException, psycopg.Error) as exc:
        code = exc.detail if isinstance(exc, HTTPException) else 'database_unavailable'
        service.logger.warning('action_write_failed request_id=%s action=%s code=%s',
                               request.state.request_id, action, code)
        raise

def create_router(authenticated):
    router = APIRouter(prefix='/api/v1', tags=['reservations'])

    @router.get('/devices')
    def devices(limit: Limit = 30, actor=Depends(authenticated)):
        return {'items': service.devices(actor, limit)}

    @router.get('/devices/{device_id}/availability')
    def availability(device_id: UUID, start_at: AwareDatetime, end_at: AwareDatetime,
                     actor=Depends(authenticated)):
        if start_at >= end_at:
            raise HTTPException(422, 'invalid_time_interval')
        return service.availability(actor, device_id, start_at, end_at)

    @router.get('/reservations')
    def reservations(limit: Limit = 30, actor=Depends(authenticated)):
        return {'items': service.list_reservations(actor, limit)}

    @router.get('/reservations/alerts')
    def reservation_alerts(response: Response, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return {'items': service.list_reservations(actor, 100, alerts=True)}

    @router.post('/reservations', status_code=201)
    def create(request: Request, response: Response, payload: ReservationInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return write(request, 'draft.create', action_drafts.prepare, actor, 'create', payload.model_dump(mode='json'), key,
                     partial(service.draft_preview, operation='create'))

    @router.post('/reservations/{reservation_id}/cancel', status_code=201)
    def cancel(request: Request, response: Response, reservation_id: UUID, payload: CancelInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        data = {'reservation_id': str(reservation_id), **payload.model_dump(mode='json')}
        return write(request, 'draft.cancel', action_drafts.prepare, actor, 'cancel', data, key,
                     partial(service.draft_preview, operation='cancel'))

    @router.post('/action-drafts/{draft_id}/approve-mcp')
    def approve_mcp(response: Response, draft_id: UUID, payload: ConfirmationInput, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return action_drafts.approve_mcp(actor, draft_id, payload.confirmation_token)

    @router.post('/action-drafts/{draft_id}/confirm')
    def confirm(request: Request, draft_id: UUID, payload: ConfirmationInput, key: Key, actor=Depends(authenticated)):
        return write(request, 'confirm', action_drafts.confirm, actor, draft_id,
                     payload.confirmation_token, key, request.state.request_id,
                     {'create': service.apply_draft, 'cancel': service.apply_draft,
                      'work_order': work_order_service.apply_draft})

    return router
