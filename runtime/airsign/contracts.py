"""Immutable local workspace, session and mandate records."""

from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Text = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=4096
    ),
]
Positive = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Limits(Record):
    max_actions: Positive
    max_seconds: Positive


def valid_path(raw: str) -> bool:
    path = PurePosixPath(raw)
    return not (
        not raw
        or raw != raw.strip()
        or not raw.isprintable()
        or not path.parts
        or str(path) != raw
        or path.is_absolute()
        or ".." in path.parts
        or any(c in raw for c in "\\:*?[]")
    )


PathText = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=4096)]


class Scope(Record):
    read: tuple[PathText, ...] = ()
    edit_with_review: tuple[PathText, ...] = ()
    exclude: tuple[PathText, ...] = ()

    @field_validator("read", "edit_with_review", "exclude")
    @classmethod
    def paths(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for value in values:
            if not valid_path(value):
                raise ValueError("Use literal, normalized project-relative paths")
        if len(set(values)) != len(values):
            raise ValueError("Repeated path")
        return values

    @model_validator(mode="after")
    def consistent(self) -> Self:
        for path in self.read + self.edit_with_review:
            if any(
                PurePosixPath(path).is_relative_to(blocked) for blocked in self.exclude
            ):
                raise ValueError("A grant falls under an excluded path")
        return self


class Mandate(Record):
    schema_version: Literal["1"] = "1"
    objective: Text
    scope: Scope
    limits: Limits
    success_criteria: Annotated[tuple[Text, ...], Field(min_length=1)]


class Workspace(Record):
    project_id: UUID
    root: Path
    owner: Text


class Agent(Record):
    provider: Text
    name: Text
    instance_id: UUID


class Binding(Record):
    project_id: UUID
    session_id: UUID
    revision: Positive


class Session(Record):
    binding: Binding
    agent: Agent
    recorded_at: datetime
    mandate: Mandate
