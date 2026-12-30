"""Deterministic previews. Only a trusted caller can supply authoritative usage."""

from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .contracts import Binding, Record, Session, valid_path

VERSION = "local-v1"
Count = Annotated[int, Field(strict=True, ge=0)]


class Request(Record):
    binding: Binding
    agent_instance_id: UUID
    operation: str
    path: str


class Usage(Record):
    actions_used: Count
    elapsed_seconds: Count


class Decision(Record):
    request: Request
    policy_version: str | None
    usage: Usage | None
    outcome: Literal["allow", "review", "deny"]
    risk: Literal["low", "medium", "high"]
    rule_id: str
    reason: str


def evaluate(
    current: Session,
    request: Request,
    usage: Usage | None,
    *,
    policy_version: str | None,
) -> Decision:
    """Evaluate one proposal against the current session, with no I/O or clock reads."""

    def result(
        outcome: Literal["allow", "review", "deny"], rule: str, reason: str
    ) -> Decision:
        risk: Literal["low", "medium", "high"] = (
            "low" if outcome == "allow" else "medium" if outcome == "review" else "high"
        )
        return Decision(
            request=request,
            usage=usage,
            policy_version=policy_version,
            outcome=outcome,
            risk=risk,
            rule_id=rule,
            reason=reason,
        )

    if policy_version != VERSION:
        return result(
            "deny", "policy.unavailable", "No supported policy version was supplied."
        )
    if (
        current.binding != request.binding
        or request.agent_instance_id != current.agent.instance_id
    ):
        return result(
            "deny",
            "identity.mismatch",
            "Project, session, revision or agent does not match.",
        )
    if usage is None:
        return result("deny", "limits.unknown", "Usage is unavailable.")
    limits = current.mandate.limits
    if usage.actions_used >= limits.max_actions:
        return result("deny", "limits.actions", "Action budget exhausted.")
    if usage.elapsed_seconds >= limits.max_seconds:
        return result("deny", "limits.time", "Session time limit reached.")
    if request.operation not in ("read", "edit"):
        return result(
            "deny",
            "operation.unsupported",
            "Only read and edit previews are supported.",
        )
    raw = request.path
    path = PurePosixPath(raw)
    if not valid_path(raw):
        return result("deny", "path.invalid", "Expected a normalized relative path.")
    scope = current.mandate.scope
    if any(path.is_relative_to(item) for item in scope.exclude):
        return result("deny", "path.excluded", "The mandate excludes this path.")
    if any(
        part.casefold() in {".env", ".git"} or part.casefold().startswith(".env.")
        for part in path.parts
    ):
        return result(
            "deny",
            "path.protected",
            "Policy protects Git metadata and environment files.",
        )
    if request.operation == "read" and raw in scope.read:
        return result(
            "allow", "read.listed", "The mandate lists this exact file for reading."
        )
    if request.operation == "edit" and raw in scope.edit_with_review:
        return result(
            "review", "edit.listed", "A reviewer must inspect the proposed change."
        )
    return result(
        "deny", "scope.unlisted", "No exact permission for this operation and file."
    )
