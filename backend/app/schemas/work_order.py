from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WorkOrderInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    device_id: UUID
    symptom: str = Field(min_length=1, max_length=2000)
    troubleshooting: str = Field(min_length=1, max_length=2000)


class StatusInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    version: int = Field(ge=1, strict=True)
    status: Literal['pending', 'in_progress', 'resolved', 'closed']
    process: str | None = Field(default=None, min_length=1, max_length=2000)
    resolution: str | None = Field(default=None, min_length=1, max_length=2000)
    closing_note: str | None = Field(default=None, min_length=1, max_length=2000)
