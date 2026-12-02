from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ModelKeySave(BaseModel):
    api_key: str = Field(min_length=20, max_length=400, description="The provider's API key; stored encrypted, never shown again")

    @field_validator("api_key")
    @classmethod
    def _one_line(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 20 or any(c.isspace() for c in value):
            raise ValueError("An API key has no spaces or line breaks")
        return value


class ModelKeyRead(BaseModel):
    provider: str = Field(description="The provider identifier, e.g. anthropic, openai, google_genai, or xai")
    label: str = Field(description="The provider's name, e.g. Anthropic")
    connected: bool = Field(description="You have connected your own key for the provider")
    last4: str | None = Field(description="The key's last four characters, when connected")
    added_by_id: uuid.UUID | None
    updated_at: datetime | None
    limit_reached_at: datetime | None = Field(
        description="When the provider last refused a run for a rate limit or quota (cleared by the next run that works)"
    )
    limit_message: str | None = Field(description="What the provider said, in a line")
    models: list[str] = Field(description="The models of this provider agents can be given")


class EffortLevelRead(BaseModel):
    name: str = Field(description="The level as the provider names it, sent as is: low, medium, high, xhigh, max, …")
    label: str = Field(description="What people see, e.g. Extra high for xhigh")


class ModelEffortRead(BaseModel):
    levels: list[EffortLevelRead] = Field(description="The levels this model accepts, lowest first")
    default: str | None = Field(default=None, description="The provider's level when none is sent, where it says")


class PersonalModelsRead(BaseModel):
    """Your own keys and default model (Account → Models)."""

    keys: list[ModelKeyRead] = Field(description="Each provider: whether you've connected your own key")
    default_model: str | None = Field(description="Your default model for new conversations; null: the project's")
    models: list[str] = Field(description="The models you can pick from")
    efforts: dict[str, ModelEffortRead] = Field(default_factory=dict, description=(
        "The effort levels of each model that has any, from its provider's models API for your key where it "
        "publishes them, else from its documentation. A model left out takes no effort level"))
    default_coding_tool: Literal["claude-code", "codex", "opencode", "fx", "antigravity"] | None = None


class DefaultCodingToolSave(BaseModel):
    default_coding_tool: Literal["claude-code", "codex", "opencode", "fx", "antigravity"] | None = None


class CodeModeSave(BaseModel):
    enabled: bool


class CodeModeRead(CodeModeSave):
    available: bool = Field(description="Whether the server enables Code Mode for new Nova turns")


class RemoteControlSave(BaseModel):
    enabled: bool


class RemoteControlRead(RemoteControlSave):
    pass


class RemotePairCreate(BaseModel):
    workspace_id: uuid.UUID
    project_key: str | None = Field(default=None, max_length=24, pattern=r"^[A-Za-z][A-Za-z0-9]*$")


class RemotePairRead(BaseModel):
    code: str
    expires_at: datetime
    ttl_seconds: int


class ModelAccessRead(BaseModel):
    ready: bool
    providers: list[str]
    models: list[str]
    can_store_keys: bool


class DefaultModelSave(BaseModel):
    default_model: str | None = Field(default=None, max_length=100, description="provider:model, or null for the project's")
