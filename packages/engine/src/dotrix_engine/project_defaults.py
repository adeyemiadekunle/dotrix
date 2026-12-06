"""Portable, review-only suggestions. This file is never a runtime authority."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

FILENAME = "dotrix.project.json"
MAX_BYTES = 16_384

ModelName = Annotated[str, StringConstraints(
    max_length=100, pattern=r"^[a-z][a-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9_./:@+\-]*$",
)]
SkillName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,39}$")]
Argument = Annotated[str, StringConstraints(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f\x7f]+$")]
Command = Annotated[list[Argument], Field(min_length=1, max_length=24)]


class ProjectDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, title="Dotrix project defaults")

    schema_hint: Annotated[str, StringConstraints(max_length=500)] | None = Field(default=None, alias="$schema")
    version: Literal[1]
    model: ModelName | None = None
    skills: list[SkillName] = Field(default_factory=list, max_length=24)
    verification: list[Command] = Field(default_factory=list, max_length=12)

    @field_validator("version", mode="before")
    @classmethod
    def check_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("version must be the integer 1")
        return value

    @field_validator("skills")
    @classmethod
    def no_duplicate_skills(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("skill names must be unique")
        return value

    def proposals(self) -> dict:
        return self.model_dump(exclude={"schema_hint", "version"}, exclude_unset=True)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field in project defaults")
        result[key] = value
    return result


def load_project_defaults(path: Path) -> ProjectDefaults:
    """Read an explicitly requested file, without loading other files or resolving schema URLs."""
    with path.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"Project defaults exceed {MAX_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except UnicodeDecodeError as exc:
        raise ValueError("Project defaults must be UTF-8 JSON") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    except RecursionError as exc:
        raise ValueError("Project defaults are nested too deeply") from exc
    try:
        return ProjectDefaults.model_validate(data)
    except ValidationError as exc:
        errors = []
        for error in exc.errors(include_url=False, include_context=False, include_input=False):
            location = error["loc"]
            field = str(location[0]) if location and location[0] in {"$schema", "version", "model", "skills", "verification"} else "file"
            errors.append(f"{field}: {error['msg']}")
        raise ValueError("; ".join(dict.fromkeys(errors))) from None
