"""Version-controlled skill content cannot expand the host's immutable tool policy."""
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

POLICY = {'equipment-guide': {'retrieve'}, 'troubleshooting': {'retrieve'},
          'repair-summary': {'prepare_work_order'}}


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=40)
    required: list[str] = Field(min_length=1, max_length=8)
    tools: list[str] = Field(max_length=8)
    stop: str = Field(min_length=1, max_length=500)
    output: str = Field(min_length=1, max_length=500)
    passage_limit: int = Field(ge=1, le=3, strict=True)
    follow_up: str = Field(max_length=500)


def load():
    data = json.loads(Path(__file__).with_name('contracts.json').read_text(encoding='utf-8'))
    if data.keys() != POLICY.keys():
        raise ValueError('invalid_skill_registry')
    skills = {name: Contract.model_validate(value).model_dump() for name, value in data.items()}
    for name, skill in skills.items():
        if not set(skill['tools']) <= POLICY[name]:
            raise ValueError('skill_tool_policy_violation')
    if skills['troubleshooting']['passage_limit'] != 1:
        raise ValueError('troubleshooting_must_be_stepwise')
    return skills


SKILLS = load()
