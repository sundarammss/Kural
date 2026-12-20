"""Trusted application boundary. Never bind Target or VoiceProof to HTTP or tool inputs."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import time, time_ns
from typing import Any

import cedarpy
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import Failure
from app.models import AuditLog, Employee, Grant, LoginSession, Shift, uid

ROOT = Path(__file__).resolve().parents[1] / "policies"
SCHEMA = json.loads((ROOT / "schema.json").read_text())
ACTIONS = SCHEMA[""]["actions"]
FIELDS = SCHEMA[""]["commonTypes"]["RequestContext"]["attributes"]
POLICY = "\n".join(
    (ROOT / file).read_text() for file in ("foundation.cedar", "operations.cedar")
)
VERSION = sha256((json.dumps(SCHEMA) + POLICY).encode()).hexdigest()[:16]
SCHEMA_HANDLE = cedarpy.Schema.from_json_str(json.dumps(SCHEMA))
POLICIES = cedarpy.PolicySet.from_str(POLICY)


def validate() -> None:
    if not cedarpy.validate_policies(POLICY, SCHEMA_HANDLE).validation_passed:
        raise RuntimeError("Invalid Kural authorization policies")


@dataclass(frozen=True)
class Actor:
    employee: Employee
    session: LoginSession


@dataclass(frozen=True)
class Target:
    kind: str
    id: str
    shop_id: str
    branch_id: str
    creator_id: str | None = None
    shift_id: str | None = None
    status: str | None = None
    discount_bp: int | None = None
    amount_paise: int | None = None
    approver_id: str | None = None

    @classmethod
    def employee(cls, e: Employee) -> "Target":
        return cls("Employee", e.id, e.shop_id, e.branch_id)

    @classmethod
    def shop(cls, e: Employee) -> "Target":
        return cls("Shop", e.shop_id, e.shop_id, e.branch_id)


@dataclass(frozen=True)
class VoiceProof:
    session_id: str
    command_id: str
    expires: int


@dataclass(frozen=True)
class FreeTurn:
    session_id: str
    employee_id: str
    shift_id: str
    command_id: str


def channel(command: str | None, proof: VoiceProof | FreeTurn | None) -> str:
    if isinstance(proof, FreeTurn):
        return "FREE"
    return "VOICE" if command is not None or proof is not None else "REST"


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def ref(kind: str, key: str) -> dict[str, str]:
    return {"type": kind, "id": key}


def evaluate(request: dict[str, Any], entities: list[dict[str, Any]]) -> Decision:
    try:
        action = request["action"]["id"]
        context = request["context"]
        applies = ACTIONS[action]["appliesTo"]
        if (
            context.keys() != FIELDS.keys()
            or request["resource"]["type"] not in applies["resourceTypes"]
            or request["principal"]["type"] != "Employee"
        ):
            return Decision(False, "invalid_context")
        result = cedarpy.is_authorized(request, POLICIES, entities, SCHEMA_HANDLE)
        if result.diagnostics.errors:
            return Decision(False, "evaluation_error")
        return Decision(
            result.allowed, "permitted" if result.allowed else "policy_denied"
        )
    except Exception:  # noqa: BLE001 - policy errors always deny
        return Decision(False, "evaluation_error")


def decide(
    db: Session,
    actor: Actor,
    action: str,
    target: Target,
    *,
    confirmed: bool = False,
    grant: Grant | None = None,
    voice: VoiceProof | FreeTurn | None = None,
    command_id: str | None = None,
) -> Decision:
    e, s = actor.employee, actor.session
    now = int(time())
    if not target.id or target.shop_id != e.shop_id or not target.branch_id:
        return Decision(False, "outside_scope")
    if e.role not in {"OWNER", "MANAGER", "CASHIER"}:
        return Decision(False, "unknown_role")
    if (
        action in {"Discount", "ModifyDraft", "ConfirmBill"}
        and target.discount_bp is None
    ):
        return Decision(False, "missing_discount")
    shift = db.scalar(
        select(Shift.id).where(
            Shift.employee_id == e.id, Shift.session_id == s.id, Shift.ended.is_(None)
        )
    )
    if isinstance(voice, FreeTurn) and (
        voice.session_id != s.id
        or voice.employee_id != e.id
        or voice.shift_id != shift
        or voice.command_id != command_id
    ):
        return Decision(False, "invalid_free_turn")
    principal = ref("Employee", e.id)
    resource = ref(target.kind, target.id)
    shop = ref("Shop", e.shop_id)
    branch = ref("Branch", e.branch_id)
    other = ref("Branch", target.branch_id)
    role = ref("Role", e.role)
    entities = []

    def add(key: dict[str, str], *parents: dict[str, str]) -> None:
        entities.append({"uid": key, "attrs": {}, "parents": list(parents)})

    add(shop)
    add(branch, shop)
    if other != branch:
        add(other, shop)
    add(role)
    add(principal, role, branch)
    if resource != principal and resource != shop:
        add(resource, other)
    if s.device_id:
        add(ref("Device", s.device_id), branch)
    approver = db.get(Employee, target.approver_id) if target.approver_id else None
    stepped = bool(
        grant
        and grant.session_id == s.id
        and grant.action == action
        and grant.resource_id == target.id
        and not grant.used
        and grant.expires > now
    )
    context = {
        "active": e.active,
        "registered": bool(
            s.device_id
            and s.employee_id == e.id
            and s.revoked is None
            and s.expires > now
        ),
        "shifted": bool(shift),
        "ownShift": bool(
            shift and target.creator_id == e.id and target.shift_id == shift
        ),
        "draft": target.status == "DRAFT",
        "completed": target.status == "CONFIRMED",
        "amount": target.amount_paise if target.amount_paise is not None else 0,
        "discount": target.discount_bp if target.discount_bp is not None else 0,
        "approved": bool(
            approver
            and approver.active
            and approver.shop_id == e.shop_id
            and approver.role == "OWNER"
            and approver.id != e.id
        ),
        "confirmed": confirmed,
        "stepped": stepped,
        "channel": channel(command_id, voice),
        "verified": bool(
            isinstance(voice, VoiceProof)
            and command_id
            and voice.session_id == s.id
            and voice.command_id == command_id
            and voice.expires > now
        ),
        "shop": {"__entity": shop},
        "branch": {"__entity": branch},
    }
    return evaluate(
        {
            "principal": principal,
            "resource": resource,
            "action": ref("Action", action),
            "context": context,
        },
        entities,
    )


def require(
    db: Session,
    actor: Actor,
    action: str,
    target: Target,
    *,
    confirmed: bool = False,
    grant_id: str | None = None,
    voice: VoiceProof | FreeTurn | None = None,
    command_id: str | None = None,
) -> None:
    # A verified tool transaction must never fall back to REST in nested services.
    if "voice_context" in db.info:
        command_id, voice = db.info["voice_context"]
    # Recheck persisted identity even if a caller retained the actor over an external wait.
    employee = db.get(Employee, actor.employee.id, populate_existing=True)
    session = db.get(LoginSession, actor.session.id, populate_existing=True)
    if employee is None or session is None:
        raise Failure(401, "Invalid session")
    actor = Actor(employee, session)
    grant = db.get(Grant, grant_id, populate_existing=True) if grant_id else None
    decision = decide(
        db,
        actor,
        action,
        target,
        confirmed=confirmed,
        grant=grant,
        voice=voice,
        command_id=command_id,
    )
    event = {
        "shop_id": actor.employee.shop_id,
        "employee_id": actor.employee.id,
        "occurred_us": time_ns() // 1000,
        "request_id": db.info.setdefault("request_id", uid()),
        "action": action,
        "resource_type": target.kind,
        "resource_id": target.id,
        "channel": channel(command_id, voice),
        "outcome": "ALLOW" if decision.allowed else "DENY",
        "reason": decision.reason,
        "policy_version": VERSION,
    }
    db.info.setdefault("decisions", []).append(event)
    db.add(AuditLog(**event))
    if not decision.allowed:
        raise Failure(403, "Access denied")
    if grant and action in ("ExportReport", "Refund", "ManageVoice"):
        grant.used = True
