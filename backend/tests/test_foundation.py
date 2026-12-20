from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import time

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import create_app
from app.core import Settings, transaction
from scripts.seed import seed

ROOT = "/api/v1"
SECRET = "t" * 48
PW = "test-password-123"
LOGIN = {"shop_code": "tea", "username": "owner", "password": PW}


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'shop.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    app = create_app(Settings(jwt_secret=SECRET))
    with TestClient(app) as client:
        yield client
    app.state.engine.dispose()


def signin(client, data=LOGIN):
    res = client.post(ROOT + "/auth/login", json=data)
    assert res.status_code == 200, res.text
    return {"Authorization": "Bearer " + res.json()["access_token"]}


def register(client, data=LOGIN):
    res = client.post(ROOT + "/shops", json={**data, "shop_name": "Tea Stall"})
    assert res.status_code == 201, res.text
    assert res.json()["role"] == "OWNER"
    return res.json()["id"], signin(client, data)


def test_seed_migration(client):
    engine = client.app.state.engine
    for expected in (True, False):
        with transaction(engine) as db:
            assert db.scalar(text("PRAGMA foreign_keys")) == 1
            assert seed(db, lambda _: PW) is expected
    with transaction(engine) as db:
        for table, count in [("shops", 1), ("branches", 1), ("employees", 3)]:
            assert db.scalar(text(f"select count(*) from {table}")) == count
        assert db.scalar(
            text("select password_hash from employees limit 1")
        ).startswith("$argon2id$")
    for username in ("owner", "manager", "cashier"):
        signin(client, dict(LOGIN, shop_code="kural", username=username))
    cfg = Config("alembic.ini")
    command.check(cfg)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def test_auth(client):
    _, auth = register(client)
    me = ROOT + "/auth/me"
    assert client.get(me).status_code == 401
    assert client.get(me, headers=auth).json()["shift_id"] is None
    for change in [
        {"password": "wrong-password"},
        {"username": "nobody"},
        {"shop_code": "other"},
    ]:
        res = client.post(ROOT + "/auth/login", json=LOGIN | change)
        assert res.status_code == 401
        assert res.headers["x-request-id"] == res.json()["request_id"]
    for change in [{"role": "OWNER"}, {"password": "short"}]:
        res = client.post(ROOT + "/auth/login", json=LOGIN | change)
        assert res.status_code == 422 and change.get("password", PW) not in res.text
    claims = jwt.decode(
        auth["Authorization"].split()[1],
        SECRET,
        algorithms=["HS256"],
        audience="kural-pos",
    )
    for changes in [
        {"exp": int(time()) - 1},
        {"aud": "other"},
        {"iss": "other"},
        {"sub": "wrong"},
    ]:
        token = jwt.encode(claims | changes, SECRET, algorithm="HS256")
        assert (
            client.get(me, headers={"Authorization": "Bearer " + token}).status_code
            == 401
        )
    assert (
        client.post(
            ROOT + "/shops", json=dict(LOGIN, shop_name="Duplicate")
        ).status_code
        == 409
    )
    new = signin(client)
    assert client.get(me, headers=auth).status_code == 401
    assert client.post(ROOT + "/auth/logout", headers=new).status_code == 204
    assert client.get(me, headers=new).status_code == 401


def test_employees(client):
    owner, auth = register(client)
    other, _ = register(client, dict(LOGIN, shop_code="other"))
    url = ROOT + "/employees"

    def patch(target, **data):
        return client.patch(
            url + "/" + target, headers=auth, json=dict(data, confirm=True)
        )

    assert patch(other, active=False).status_code == 404
    assert patch(owner, role="CASHIER").status_code == 409
    assert patch(owner, active=False).status_code == 409
    hire = {"username": "alex", "password": PW, "role": "CASHIER"}
    assert client.post(url, json=hire, headers=auth).status_code == 422
    res = client.post(url, json=hire | {"confirm": True}, headers=auth)
    assert res.status_code == 201
    target = res.json()["id"]
    assert len(client.get(url, headers=auth).json()) == 2
    creds = dict(LOGIN, username="alex")
    cashier = signin(client, creds)
    assert client.get(url, headers=cashier | {"X-Role": "OWNER"}).status_code == 403
    assert (
        client.patch(
            url + "/" + target, json={"role": "OWNER", "confirm": True}, headers=cashier
        ).status_code
        == 403
    )
    assert client.post(ROOT + "/shifts", headers=cashier).status_code == 201
    assert patch(target, role="MANAGER").status_code == 200
    assert client.get(ROOT + "/auth/me", headers=cashier).status_code == 401
    manager = signin(client, creds)
    assert client.get(url, headers=manager).status_code == 403
    assert patch(target, active=False).status_code == 200
    assert client.get(ROOT + "/auth/me", headers=manager).status_code == 401
    assert client.post(ROOT + "/auth/login", json=creds).status_code == 401
    assert patch(target, active=True).status_code == 200
    signin(client, creds)


def test_shifts(client):
    _, auth = register(client)
    url = ROOT + "/shifts"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(url, headers=auth), range(2)))
    assert sorted(r.status_code for r in responses) == [201, 409]
    active = client.get(ROOT + "/auth/me", headers=auth).json()["shift_id"]
    assert active
    end = client.post(url + "/current/end", headers=auth)
    assert end.json()["id"] == active and end.json()["ended_at"]
    assert client.post(url + "/current/end", headers=auth).status_code == 409
    assert client.post(url, headers=auth).status_code == 201
    assert client.post(ROOT + "/auth/logout", headers=auth).status_code == 204
    with transaction(client.app.state.engine) as db:
        assert db.scalar(text("select count(*) from shifts where ended is null")) == 0


def test_limits_and_seed_isolation(client):
    register(client, dict(LOGIN, shop_code="Kural"))
    with pytest.raises(ValueError), transaction(client.app.state.engine) as db:
        seed(db, lambda _: PW)
    for _ in range(18):
        assert client.post(ROOT + "/auth/login", json={}).status_code == 422
    assert client.post(ROOT + "/auth/login", json=LOGIN).status_code == 429


def test_denied_on_cedar_failure(client, monkeypatch):
    _, auth = register(client)
    monkeypatch.setattr("app.authorization.POLICIES", "invalid")
    assert client.get(ROOT + "/employees", headers=auth).status_code == 403


def test_rollback_failed_seed(client):
    with pytest.raises(ValueError), transaction(client.app.state.engine) as db:
        seed(db, lambda prompt: PW if prompt.startswith("Owner") else "short")
    with transaction(client.app.state.engine) as db:
        assert db.scalar(text("select count(*) from shops")) == 0


def test_audit_and_reauthentication(client):
    from app.authorization import Target, require
    from app.core import Failure
    from app.identity import authenticate

    _owner, auth = register(client)
    _, other = register(client, dict(LOGIN, shop_code="else"))
    staff = client.post(
        ROOT + "/employees",
        headers=auth,
        json={"role": "CASHIER", "username": "alex", "password": PW, "confirm": True},
    )
    cashier = signin(client, dict(LOGIN, username="alex"))
    reject = client.get(ROOT + "/audit", headers=cashier)
    assert reject.status_code == 403
    rows = client.get(ROOT + "/audit", headers=auth).json()
    by_id = {r["request_id"]: r for r in rows}
    assert by_id[reject.headers["x-request-id"]]["outcome"] == "DENY"
    assert by_id[staff.headers["x-request-id"]]["outcome"] == "ALLOW"
    assert all(r["policy_version"] and r["channel"] == "REST" for r in rows)
    assert PW not in str(rows)
    assert (
        client.get(
            ROOT + "/audit", headers=other, params={"cursor": rows[0]["id"]}
        ).status_code
        == 422
    )
    assert all(
        r["shop_id"] != rows[0]["shop_id"]
        for r in client.get(ROOT + "/audit", headers=other).json()
    )
    page = client.get(
        ROOT + "/audit", headers=auth, params={"cursor": rows[0]["id"], "limit": 1}
    )
    assert page.json() == rows[1:2]
    assert (
        client.get(
            ROOT + "/audit", headers=auth, params={"end": "2000-01-01T00:00:00Z"}
        ).json()
        == []
    )
    data = {"action": "ExportReport", "resource_id": "daily", "password": PW}
    endpoint = ROOT + "/auth/step-up"
    assert (
        client.post(
            endpoint, headers=auth, json=data | {"password": "wrong-password"}
        ).status_code
        == 401
    )
    assert (
        client.post(endpoint, headers=auth, json=data | {"verified": True}).status_code
        == 422
    )
    proof = client.post(endpoint, headers=auth, json=data).json()["grant_id"]

    def use(headers):
        with transaction(client.app.state.engine) as db:
            user = authenticate(
                db, Settings(jwt_secret=SECRET), headers["Authorization"].split()[1]
            )
            e = user.employee
            require(
                db,
                user,
                "ExportReport",
                Target("Report", "daily", e.shop_id, e.branch_id),
                confirmed=True,
                grant_id=proof,
            )

    with pytest.raises(Failure):
        use(other)
    use(auth)
    with pytest.raises(Failure):
        use(auth)


def test_compose_panel_seed(client):
    from scripts.container_start import populate

    for password in [PW, "never-reset-this"]:
        with transaction(client.app.state.engine) as db:
            populate(db, Settings(jwt_secret=SECRET, tax_bp=0), password)
    for username in ("cashier", "manager", "owner"):
        headers = signin(client, dict(LOGIN, shop_code="kural", username=username))
    bills = client.get(ROOT + "/bills", headers=headers).json()
    assert len(bills) == 4
    assert sum(b["total_paise"] for b in bills) == 26300
    assert {b["tender"] for b in bills} == {"Cash", "Card", "UPI"}
    assert len(client.get(ROOT + "/products", headers=headers).json()) == 10
    stock = client.get(ROOT + "/inventory", headers=headers).json()
    assert any(i["low"] for i in stock)
    assert next(i["balance"] for i in stock if i["name"] == "Milk") == 19220
