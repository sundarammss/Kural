"""Real local Cedar. Domain snapshots and voice proofs here are synthetic fixtures."""

from dataclasses import replace
from time import time

import cedarpy
import pytest
from sqlalchemy import select

from app import authorization as az
from app.authorization import Actor, Target, VoiceProof, decide, require
from app.core import Failure, database, transaction
from app.models import (
    AuditLog,
    Base,
    Branch,
    Employee,
    Grant,
    LoginSession,
    Shift,
    Shop,
)

COMMON = {
    "Self",
    "Logout",
    "StartShift",
    "EndShift",
    "ManageVoice",
    "StepUp",
    "Transcribe",
    "FreeTranscribe",
    "ViewProducts",
    "ViewStock",
    "CreateDraft",
    "ModifyDraft",
    "ConfirmBill",
    "Discount",
    "ShiftSales",
}
MANAGEMENT = {
    "ViewCredit",
    "RecordCredit",
    "ManageInventory",
    "PrepareInventory",
    "RecordPurchase",
    "BranchSales",
    "CancelBill",
    "Refund",
}
OWNER = {
    "ChangeEmployee",
    "ViewEmployees",
    "CreateEmployee",
    "ManagePermissions",
    "ManageSettings",
    "ViewAudit",
    "ShopSales",
    "ManageProducts",
    "ManageRecipes",
    "ApproveCancellation",
    "ExportReport",
}
ROLES = {
    "CASHIER": COMMON,
    "MANAGER": COMMON | MANAGEMENT,
    "OWNER": COMMON | MANAGEMENT | OWNER,
}


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    engine = database(
        "sqlite:///" + str(tmp_path_factory.mktemp("policy") / "cases.db")
    )
    Base.metadata.create_all(engine)
    with transaction(engine) as db:
        db.add(Shop(id="stall", code="tea", name="Tea"))
        db.flush()
        db.add(Branch(id="main", shop_id="stall", name="Main"))
        db.flush()
        for name in [*ROLES, "second"]:
            db.add(
                Employee(
                    id=name,
                    username=name,
                    branch_id="main",
                    shop_id="stall",
                    role="OWNER" if name == "second" else name,
                    password_hash="unused",
                )
            )
            db.flush()
            db.add(
                LoginSession(
                    id=name, employee_id=name, issued=1, expires=int(time()) + 3600
                )
            )
            db.flush()
            db.add(Shift(id=name, session_id=name, employee_id=name, started=1))
    yield engine
    engine.dispose()


def actor(db, role):
    return Actor(db.get(Employee, role), db.get(LoginSession, role))


def resource(role, action):
    kind = az.ACTIONS[action]["appliesTo"]["resourceTypes"][0]
    key = {"Employee": role, "Shop": "stall"}.get(kind, "record")
    status = (
        "CONFIRMED"
        if action in ["CancelBill", "ApproveCancellation", "Refund"]
        else "DRAFT"
    )
    return Target(kind, key, "stall", "main", role, role, status, 0, 500000, "second")


def grant(role, action):
    return Grant(
        session_id=role,
        action=action,
        resource_id=resource(role, action).id,
        expires=int(time()) + 60,
        used=False,
    )


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("action", az.ACTIONS)
def test_matrix(engine, role, action):
    assert set(az.ACTIONS) == ROLES["OWNER"]
    with transaction(engine) as db:
        result = decide(
            db,
            actor(db, role),
            action,
            resource(role, action),
            confirmed=True,
            grant=grant(role, action),
            voice=VoiceProof(role, "command", int(time()) + 60)
            if action == "Transcribe"
            else None,
            command_id="command" if action == "Transcribe" else None,
        )
        assert result.reason in ("permitted", "policy_denied")
        assert result.allowed == (action in ROLES[role])


@pytest.mark.parametrize(
    ("role", "cap"), [("CASHIER", 500), ("MANAGER", 1500), ("OWNER", 1500)]
)
def test_limits(engine, role, cap):
    with transaction(engine) as db:
        user = actor(db, role)
        for action in ["ModifyDraft", "ConfirmBill", "Discount"]:
            bill = resource(role, action)
            for bp in [-1, None, cap - 1, cap, cap + 1]:
                assert decide(
                    db, user, action, replace(bill, discount_bp=bp), confirmed=True
                ).allowed == (bp in (cap, cap - 1))
            for fields in [
                {"creator_id": "else"},
                {"shift_id": "else"},
                {"status": "CONFIRMED"},
            ]:
                assert not decide(
                    db, user, action, replace(bill, **fields), confirmed=True
                ).allowed
        assert not decide(db, user, "ConfirmBill", bill).allowed
        assert not decide(
            db,
            user,
            "ShiftSales",
            replace(resource(role, "ShiftSales"), creator_id="else"),
        ).allowed


def test_context(engine, monkeypatch):
    with transaction(engine) as db:
        user = actor(db, "CASHIER")
        product = resource("CASHIER", "ViewProducts")

        def check(target=product, **kw):
            return decide(db, user, "ViewProducts", target, **kw).allowed

        assert not check(replace(product, branch_id="other"))
        assert not check(replace(product, shop_id="other"))
        assert not check(replace(product, kind="Report"))
        proof = VoiceProof("CASHIER", "command", int(time()) + 60)
        assert check(command_id="command", voice=proof)
        for v in [
            None,
            replace(proof, expires=1),
            replace(proof, session_id="OWNER"),
            replace(proof, command_id="other"),
        ]:
            assert not check(command_id="command", voice=v)
        for obj, key, value in [
            (user.employee, "active", False),
            (user.session, "device_id", ""),
            (user.session, "revoked", 1),
            (user.session, "expires", 2),
            (db.get(Shift, "CASHIER"), "ended", 2),
        ]:
            original = getattr(obj, key)
            setattr(obj, key, value)
            assert not check()
            setattr(obj, key, original)
        # A second, erroneous policy must override an otherwise clean Allow.
        monkeypatch.setattr(
            az,
            "POLICIES",
            cedarpy.PolicySet.from_str(
                az.POLICY
                + " permit(principal,action,resource) when { context.missing };"
            ),
        )
        assert decide(db, user, "ViewProducts", product).reason == "evaluation_error"
        original_eval = az.evaluate

        def omit(req, entities):
            del req["context"]["verified"]
            return original_eval(req, entities)

        monkeypatch.setattr(az, "evaluate", omit)
        assert decide(db, user, "ViewProducts", product).reason == "invalid_context"


def test_refund_and_approval(engine):
    with transaction(engine) as db:
        user = actor(db, "MANAGER")
        bill = resource("MANAGER", "Refund")
        proof = grant("MANAGER", "Refund")
        for amount in (None, -1, 0, 499999, 500000, 500001):
            assert decide(
                db,
                user,
                "Refund",
                replace(bill, amount_paise=amount),
                confirmed=True,
                grant=proof,
            ).allowed == (amount in (499999, 500000))
        for field, value in [
            ("used", True),
            ("session_id", "other"),
            ("action", "ExportReport"),
            ("resource_id", "other"),
            ("expires", 0),
        ]:
            invalid = grant("MANAGER", "Refund")
            setattr(invalid, field, value)
            assert not decide(
                db, user, "Refund", bill, confirmed=True, grant=invalid
            ).allowed
        assert not decide(db, user, "Refund", bill, confirmed=True).allowed
        assert not decide(db, user, "Refund", bill, grant=proof).allowed
        for approver in (None, "MANAGER", "CASHIER"):
            assert not decide(
                db,
                user,
                "CancelBill",
                replace(bill, approver_id=approver),
                confirmed=True,
            ).allowed
        owner = actor(db, "OWNER")
        assert not decide(
            db, owner, "CancelBill", replace(bill, approver_id="OWNER"), confirmed=True
        ).allowed
        assert not decide(
            db, owner, "ExportReport", resource("OWNER", "ExportReport"), confirmed=True
        ).allowed


def test_deny_survives_rollback(engine):
    with pytest.raises(Failure), transaction(engine) as db:
        db.info["request_id"] = "rollback"
        user = actor(db, "CASHIER")
        require(db, user, "Self", Target.employee(user.employee))
        user.employee.username = "should_rollback"
        db.flush()
        require(
            db,
            user,
            "ExportReport",
            resource("CASHIER", "ExportReport"),
            command_id="cmd",
        )
    with transaction(engine) as db:
        assert db.get(Employee, "CASHIER").username == "CASHIER"
        rows = db.scalars(
            select(AuditLog).where(AuditLog.request_id == "rollback")
        ).all()
        assert {(r.action, r.outcome, r.channel) for r in rows} == {
            ("Self", "ROLLED_BACK", "REST"),
            ("ExportReport", "DENY", "VOICE"),
        }


def test_stale_actor_cannot_keep_authority(engine):
    with transaction(engine) as db:
        stale = actor(db, "second")
    with transaction(engine) as db:
        db.get(LoginSession, "second").revoked = int(time())
    with pytest.raises(Failure), transaction(engine) as db:
        require(db, stale, "ViewAudit", Target.shop(stale.employee))


def test_invalid_policy_rejects_startup(monkeypatch):
    monkeypatch.setattr(
        az, "POLICY", 'permit(principal,action == Action::"Unknown",resource);'
    )
    with pytest.raises(RuntimeError):
        az.validate()
