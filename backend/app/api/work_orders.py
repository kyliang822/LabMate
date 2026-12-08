from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from backend.app.api.reservations import Key, Limit, write
from backend.app.schemas.work_order import StatusInput, WorkOrderInput
from backend.app.services import action_drafts, work_order_service as service


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1/work-orders', tags=['work orders'])

    @router.post('', status_code=201)
    def create(request: Request, response: Response, payload: WorkOrderInput, key: Key, actor=Depends(authenticated)):
        response.headers['Cache-Control'] = 'no-store'
        return write(request, 'draft.work_order', action_drafts.prepare, actor, 'work_order',
                     payload.model_dump(mode='json'), key, service.preview)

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
