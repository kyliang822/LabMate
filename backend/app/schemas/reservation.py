from datetime import timezone
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class ReservationInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_id: UUID
    start_at: AwareDatetime
    end_at: AwareDatetime

    @field_validator('start_at', 'end_at')
    @classmethod
    def utc(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode='after')
    def ordered(self):
        if self.start_at >= self.end_at:
            raise ValueError('end must be after start')
        return self


class CancelInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    reason: str | None = Field(default=None, min_length=1, max_length=500)


class ConfirmationInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmation_token: str = Field(pattern=r'^[a-f0-9]{64}$')
