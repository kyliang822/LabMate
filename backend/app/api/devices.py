from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.app.api.reservations import Key
from backend.app.services import device_service


class DeviceInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    model: str = Field(default='', max_length=100)
    location: str = Field(default='', max_length=200)
    state: Literal['available','disabled','maintenance'] = 'available'


class DeviceUpdate(DeviceInput):
    version: int = Field(ge=0, strict=True)


def create_router(authenticated):
    router = APIRouter(prefix='/api/v1', tags=['devices'])

    @router.get('/auth/me')
    def me(actor=Depends(authenticated)):
        return {key: actor[key] for key in ('id','lab_id','role')}

    @router.get('/devices/{device_id}')
    def get(device_id: UUID, actor=Depends(authenticated)):
        return device_service.get(actor, device_id)

    @router.post('/devices', status_code=201)
    def create(body: DeviceInput, key: Key, request: Request, actor=Depends(authenticated)):
        return device_service.write(actor, None, body.model_dump(), key, request.state.request_id)

    @router.put('/devices/{device_id}')
    def update(device_id: UUID, body: DeviceUpdate, key: Key, request: Request, actor=Depends(authenticated)):
        return device_service.write(actor, device_id, body.model_dump(), key, request.state.request_id)

    @router.get('/devices/{device_id}/schedule')
    def schedule(device_id: UUID, start_at: AwareDatetime, end_at: AwareDatetime, actor=Depends(authenticated)):
        if not start_at < end_at or end_at - start_at > timedelta(days=31):
            raise HTTPException(422, 'invalid_time_interval')
        return device_service.schedule(actor, device_id, start_at, end_at)

    @router.delete('/devices/{device_id}')
    def delete(device_id: UUID, key: Key, request: Request, version: int=Query(ge=0), actor=Depends(authenticated)):
        return device_service.delete(actor,device_id,version,key,request.state.request_id)

    return router
