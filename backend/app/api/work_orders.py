import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.reservations import Key, Limit, write
from backend.app.schemas.work_order import StatusInput, WorkOrderInput
from backend.app.services import action_drafts, work_order_service as service



class RepairNote(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    device_id: UUID
    note: str = Field(min_length=1, max_length=4000)


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1/work-orders', tags=['work orders'])

    @router.post('', status_code=201)
    def create(request: Request, response: Response, payload: WorkOrderInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return write(request, 'draft.work_order', action_drafts.prepare, actor, 'work_order',
                     payload.model_dump(mode='json'), key, service.preview)

    @router.post('/draft-from-note', status_code=201)
    def note_draft(request: Request, response: Response, payload: RepairNote, key: Key,
                   actor=Depends(authenticated)):
        parts = re.split(r'\n[ \t]*已做排查[：:][ \t]*', payload.note, maxsplit=1)
        symptom = parts[0].strip()
        troubleshooting = parts[1].strip() if len(parts) == 2 else '尚未排查'
        if not symptom or not troubleshooting or max(len(symptom), len(troubleshooting)) > 2000:
            raise HTTPException(422, 'invalid_repair_note')
        fields = WorkOrderInput(device_id=payload.device_id, symptom=symptom, troubleshooting=troubleshooting)
        return create(request, response, fields, key, actor)

    @router.get('')
    def list_orders(limit: Limit = 30, actor=Depends(authenticated)):
        return {'items': service.list_orders(actor, limit)}

    @router.get('/{order_id}')
    def detail(order_id: UUID, actor=Depends(authenticated)):
        return service.detail(actor, order_id)

    @router.patch('/{order_id}/status')
    def update(request: Request, order_id: UUID, payload: StatusInput, key: Key, actor=Depends(authenticated)):
        return write(request, 'work_order.status', service.update, actor, order_id,
                     payload.model_dump(mode='json'), key, request.state.request_id)

    return router
