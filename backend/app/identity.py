"""Session-bound foundation services. Call inside a single transaction."""

from datetime import UTC, datetime
from time import time
from typing import Any

import jwt
from pwdlib import PasswordHash
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.authorization import Actor, Target, require
from app.contracts import Change, Hire, Login, Register, StepUp
from app.core import Failure, Settings
from app.models import Branch, Employee, Grant, LoginSession, Shift, Shop

HASH = PasswordHash.recommended()
DUMMY = HASH.hash("never-an-account")
ISSUER = "kural"
AUDIENCE = "kural-pos"
Json = dict[str, Any]


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


def public(e: Employee) -> Json:
    return {
        "id": e.id,
        "shop_id": e.shop_id,
        "branch_id": e.branch_id,
        "username": e.username,
        "role": e.role,
        "active": e.active,
    }


def bootstrap(db: Session, data: Register, *, demo: bool = False) -> Employee:
    shop = Shop(code=data.shop_code, name=data.shop_name, demo=demo)
    db.add(shop)
    db.flush()
    branch = Branch(shop_id=shop.id, name="Main")
    db.add(branch)
    db.flush()
    employee = Employee(
        shop_id=shop.id,
        branch_id=branch.id,
        username=data.username,
        role="OWNER",
        password_hash=HASH.hash(data.password.get_secret_value()),
    )
    db.add(employee)
    db.flush()
    return employee


def revoke(db: Session, employee_id: str, now: int) -> None:
    db.execute(
        update(Shift)
        .where(Shift.employee_id == employee_id, Shift.ended.is_(None))
        .values(ended=now)
    )
    db.execute(
        update(LoginSession)
        .where(LoginSession.employee_id == employee_id, LoginSession.revoked.is_(None))
        .values(revoked=now)
    )


def login(db: Session, settings: Settings, data: Login) -> Json:
    employee = db.scalar(
        select(Employee)
        .join(Shop, Shop.id == Employee.shop_id)
        .where(Shop.code == data.shop_code, Employee.username == data.username)
    )
    valid = HASH.verify(
        data.password.get_secret_value(), employee.password_hash if employee else DUMMY
    )
    if not employee or not valid or not employee.active:
        raise Failure(401, "Invalid credentials")
    now = int(time())
    revoke(db, employee.id, now)
    session = LoginSession(
        employee_id=employee.id, issued=now, expires=now + settings.session_minutes * 60
    )
    db.add(session)
    db.flush()
    token = jwt.encode(
        {
            "sub": employee.id,
            "sid": session.id,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": session.expires,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return {
        "shop_name": db.scalar(select(Shop.name).where(Shop.id == employee.shop_id)),
        "access_token": token,
        "token_type": "bearer",
        "expires_at": iso(session.expires),
        "device_id": session.device_id,
        "employee": public(employee),
    }


def authenticate(db: Session, settings: Settings, token: str) -> Actor:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "sid", "iat", "exp", "iss", "aud"]},
        )
    except jwt.InvalidTokenError as error:
        raise Failure(401, "Invalid session") from error
    session = db.get(LoginSession, claims["sid"])
    if (
        not session
        or session.employee_id != claims["sub"]
        or session.revoked is not None
        or session.expires <= int(time())
    ):
        raise Failure(401, "Invalid session")
    employee = db.get(Employee, session.employee_id)
    if not employee or not employee.active:
        raise Failure(401, "Invalid session")
    return Actor(employee, session)


def employees(db: Session, actor: Actor) -> list[Json]:
    require(db, actor, "ViewEmployees", Target.shop(actor.employee))
    return [
        public(e)
        for e in db.scalars(
            select(Employee)
            .where(Employee.shop_id == actor.employee.shop_id)
            .order_by(Employee.username)
        )
    ]


def hire(db: Session, actor: Actor, data: Hire) -> Json:
    require(
        db, actor, "CreateEmployee", Target.shop(actor.employee), confirmed=data.confirm
    )
    e = Employee(
        shop_id=actor.employee.shop_id,
        branch_id=actor.employee.branch_id,
        username=data.username,
        role=data.role,
        password_hash=HASH.hash(data.password.get_secret_value()),
    )
    db.add(e)
    db.flush()
    return public(e)


def change(db: Session, actor: Actor, employee_id: str, data: Change) -> Json:
    e = db.scalar(
        select(Employee).where(
            Employee.id == employee_id, Employee.shop_id == actor.employee.shop_id
        )
    )
    if not e:
        # Hide tenant existence while keeping a correlated denial.
        try:
            require(
                db, actor, "ChangeEmployee", Target("Employee", "unavailable", "", "")
            )
        except Failure as exc:
            raise Failure(404, "Employee unavailable") from exc
        raise Failure(404, "Employee unavailable")
    require(db, actor, "ChangeEmployee", Target.employee(e), confirmed=data.confirm)
    if (
        e.active
        and e.role == "OWNER"
        and (data.active is False or data.role in ("MANAGER", "CASHIER"))
    ):
        count = db.scalar(
            select(func.count())
            .select_from(Employee)
            .where(
                Employee.shop_id == e.shop_id, Employee.active, Employee.role == "OWNER"
            )
        )
        if count == 1:
            raise Failure(409, "An active owner is required")
    before = (e.role, e.active)
    if data.role is not None:
        e.role = data.role
    if data.active is not None:
        e.active = data.active
    if before != (e.role, e.active):
        revoke(db, e.id, int(time()))
    return public(e)


def current(db: Session, actor: Actor) -> Shift | None:
    return db.scalar(
        select(Shift).where(Shift.session_id == actor.session.id, Shift.ended.is_(None))
    )


def profile(db: Session, actor: Actor) -> Json:
    require(db, actor, "Self", Target.employee(actor.employee))
    shift = current(db, actor)
    return {
        "employee": public(actor.employee),
        "device_id": actor.session.device_id,
        "shift_id": shift.id if shift else None,
    }


def logout(db: Session, actor: Actor) -> None:
    require(db, actor, "Logout", Target.employee(actor.employee))
    revoke(db, actor.employee.id, int(time()))


def shift(db: Session, actor: Actor, *, start: bool) -> Json:
    require(
        db,
        actor,
        "StartShift" if start else "EndShift",
        Target.employee(actor.employee),
    )
    now = int(time())
    row = current(db, actor)
    if start:
        if row:
            raise Failure(409, "Shift already started")
        row = Shift(
            employee_id=actor.employee.id, session_id=actor.session.id, started=now
        )
        db.add(row)
        db.flush()
    else:
        if not row:
            raise Failure(409, "No open shift")
        row.ended = now
    return {
        "id": row.id,
        "started_at": iso(row.started),
        "ended_at": iso(row.ended) if row.ended else None,
    }


def step_up(db: Session, actor: Actor, data: StepUp) -> Json:
    require(db, actor, "StepUp", Target.employee(actor.employee))
    if not HASH.verify(data.password.get_secret_value(), actor.employee.password_hash):
        raise Failure(401, "Invalid credentials")
    grant = Grant(
        session_id=actor.session.id,
        action=data.action,
        resource_id=data.resource_id,
        expires=min(int(time()) + 300, actor.session.expires),
    )
    db.add(grant)
    db.flush()
    return {"grant_id": grant.id, "expires_at": iso(grant.expires)}
