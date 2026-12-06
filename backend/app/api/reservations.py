from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response

from backend.app.schemas.reservation import CancelInput, ConfirmationInput, ReservationInput
from backend.app.services import reservation_service as service

Key = Annotated[str, Header(alias='Idempotency-Key', min_length=1, max_length=128, pattern=r'^[!-~]+$')]
Limit = Annotated[int, Query(ge=1, le=100)]


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1', tags=['reservations'])

    def write(request, action, operation, *args):
        try:
            return operation(*args)
        except (HTTPException, psycopg.Error) as exc:
            code = exc.detail if isinstance(exc, HTTPException) else 'database_unavailable'
            service.logger.warning('reservation_write_failed request_id=%s action=%s code=%s',
                                   request.state.request_id, action, code)
            raise

    @router.get('/devices')
    def devices(limit: Limit = 30, actor=Depends(authenticated)):
        return {'items': service.devices(actor, limit)}

    @router.get('/reservations')
    def reservations(limit: Limit = 30, actor=Depends(authenticated)):
        return {'items': service.list_reservations(actor, limit)}

    @router.post('/reservations', status_code=201)
    def create(request: Request, response: Response, payload: ReservationInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return write(request, 'draft.create', service.prepare, actor, 'create', payload.model_dump(mode='json'), key)

    @router.post('/reservations/{reservation_id}/cancel', status_code=201)
    def cancel(request: Request, response: Response, reservation_id: UUID, payload: CancelInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        data = {'reservation_id': str(reservation_id), **payload.model_dump(mode='json')}
        return write(request, 'draft.cancel', service.prepare, actor, 'cancel', data, key)

    @router.post('/action-drafts/{draft_id}/confirm')
    def confirm(request: Request, draft_id: UUID, payload: ConfirmationInput, key: Key, actor=Depends(authenticated)):
        return write(request, 'confirm', service.confirm, actor, draft_id,
                     payload.confirmation_token, key, request.state.request_id)

    return router
