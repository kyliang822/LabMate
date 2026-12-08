"""Fixed LabMate MCP discovery schemas and business service dispatch."""
from datetime import datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID

from backend.app.schemas.reservation import ReservationInput
from backend.app.services import action_drafts, reservation_service, work_order_service


class Devices(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    status: Literal['available', 'unavailable'] | None = None
    limit: int = Field(default=30, ge=1, le=100, strict=True)


class Draft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    draft_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=128, pattern=r'^[!-~]+$')


class WorkOrder(BaseModel):
    model_config = ConfigDict(extra='forbid')
    work_order_id: UUID


TOOLS = {
    'query_devices': (Devices, 'List visible laboratory devices.'),
    'query_availability': (ReservationInput, 'Check availability at query time for a half-open interval.'),
    'create_reservation': (Draft, 'Consume an approved reservation creation draft.'),
    'cancel_reservation': (Draft, 'Consume an approved reservation cancellation draft.'),
    'create_work_order': (Draft, 'Consume an approved repair draft.'),
    'query_work_order_status': (WorkOrder, 'Read the authorized work order and its status history.'),
}
WRITES = {
    'create_reservation': ('create', reservation_service.apply_draft),
    'cancel_reservation': ('cancel', reservation_service.apply_draft),
    'create_work_order': ('work_order', work_order_service.apply_draft),
}



class DeviceItem(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_id: UUID
    name: str
    available: bool = Field(strict=True)


class DeviceList(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[DeviceItem]


class Availability(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_id: UUID
    start_at: datetime
    end_at: datetime
    available: bool = Field(strict=True)


class ReservationResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reservation_id: UUID
    device_id: UUID
    user_id: UUID
    start_at: datetime
    end_at: datetime
    status: Literal['active', 'cancelled']


class RepairResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    work_order_id: UUID
    device_id: UUID
    user_id: UUID
    symptom: str
    troubleshooting: str
    status: Literal['pending', 'in_progress', 'resolved', 'closed']
    assignee_id: UUID | None
    version: int = Field(ge=1, strict=True)
    created_at: datetime


class WorkOrderEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)
    actor_id: UUID
    from_status: str | None
    to_status: str
    details: dict[str, str]
    occurred_at: datetime


class RepairDetail(RepairResult):
    device_name: str
    history: list[WorkOrderEvent]


OUTPUTS = {
    'query_devices': DeviceList,
    'query_availability': Availability,
    'create_reservation': ReservationResult,
    'cancel_reservation': ReservationResult,
    'create_work_order': RepairResult,
    'query_work_order_status': RepairDetail,
}


def invoke(name, actor, payload, proof, request_id):
    if name in WRITES:
        if not proof:
            raise HTTPException(403, 'approval_required')
        operation, handler = WRITES[name]
        def checked_handler(db, actor, draft, request_id):
            row = handler(db, actor, draft, request_id)
            OUTPUTS[name].model_validate(row)
            return row

        return action_drafts.confirm(actor, payload.draft_id, proof, payload.idempotency_key,
                                     request_id, {operation: checked_handler}, mcp=True)
    if name == 'query_devices':
        available = None if payload.status is None else payload.status == 'available'
        return {'items': reservation_service.devices(actor, payload.limit, payload.name, available)}
    if name == 'query_availability':
        return reservation_service.availability(actor, payload.device_id, payload.start_at, payload.end_at)
    return work_order_service.detail(actor, payload.work_order_id)
