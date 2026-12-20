"""Owner-only chronological decision history. Cursor is the last returned event ID."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.authorization import Actor, Target, require
from app.core import Failure
from app.models import AuditLog


def history(
    db: Session,
    actor: Actor,
    limit: int,
    cursor: str | None,
    start: datetime | None,
    end: datetime | None,
) -> list[dict[str, Any]]:
    require(db, actor, "ViewAudit", Target.shop(actor.employee))
    if any(dt and dt.tzinfo is None for dt in (start, end)) or (
        start and end and end <= start
    ):
        raise Failure(422, "Invalid time range")
    scope = AuditLog.shop_id == actor.employee.shop_id
    query = select(AuditLog).where(scope)
    if cursor:
        last = db.scalar(select(AuditLog).where(scope, AuditLog.id == cursor))
        if not last:
            raise Failure(422, "Invalid cursor")
        query = query.where(
            tuple_(AuditLog.occurred_us, AuditLog.id) < (last.occurred_us, last.id)
        )
    if start:
        query = query.where(AuditLog.occurred_us >= int(start.timestamp() * 1000000))
    if end:
        query = query.where(AuditLog.occurred_us < int(end.timestamp() * 1000000))
    rows = db.scalars(
        query.order_by(AuditLog.occurred_us.desc(), AuditLog.id.desc()).limit(limit)
    )
    return [
        {
            "id": r.id,
            "timestamp": datetime.fromtimestamp(
                r.occurred_us / 1000000, UTC
            ).isoformat(),
            "employee_id": r.employee_id,
            "shop_id": r.shop_id,
            "action": r.action,
            "channel": r.channel,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "outcome": r.outcome,
            "reason": r.reason,
            "request_id": r.request_id,
            "policy_version": r.policy_version,
        }
        for r in rows
    ]
