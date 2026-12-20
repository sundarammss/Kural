from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, update

from app.api import create_app
from app.core import Settings, transaction
from app.models import (
    AuditLog,
    Bill,
    Ingredient,
    Movement,
    Payment,
    Pending,
    Product,
    Recipe,
)
from scripts.seed import seed

ROOT = "/api/v1"
PASSWORD = "test-password-123"


class Counter:
    def __init__(self, client, settings):
        self.client = client
        self.settings = settings
        self.engine = client.app.state.engine
        self.cash = self.login("cashier")
        self.owner = self.login("owner")
        self.manager = self.login("manager")
        self.products = {p["name"]: p for p in self.get("/products")}
        self.items = [
            self.item("Tea", 2),
            self.item("Coffee", 1),
            self.item("Vadai", 3),
        ]

    def login(self, name):
        token = self.client.post(
            ROOT + "/auth/login",
            json={"shop_code": "kural", "username": name, "password": PASSWORD},
        ).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert self.client.post(ROOT + "/shifts", headers=headers).status_code == 201
        return headers

    def item(self, name, qty):
        return {"product_id": self.products[name]["id"], "quantity": qty}

    def get(self, path, auth=None):
        r = self.client.get(ROOT + path, headers=auth or self.cash)
        assert r.status_code == 200, r.text
        return r.json()

    def draft(self, items=None, discount=0, auth=None):
        r = self.client.post(
            ROOT + "/bills",
            headers=auth or self.cash,
            json={"items": items or self.items, "discount_bp": discount},
        )
        assert r.status_code == 201, r.text
        return r.json()

    def preview(self, b=None, tender="UPI", auth=None):
        b = b or self.draft()
        r = self.client.post(
            ROOT + "/bills/" + b["id"] + "/preview",
            headers=auth or self.cash,
            json={"version": b["version"], "tender": tender},
        )
        assert r.status_code == 200, r.text
        return r.json()

    def confirm(self, p, key="abcd", auth=None):
        return self.client.post(
            ROOT + "/actions/" + p["action_id"] + "/confirm",
            headers={**(auth or self.cash), "Idempotency-Key": key},
            json={"confirm": True},
        )

    def balances(self):
        return {i["name"]: i["balance"] for i in self.get("/inventory")}


@pytest.fixture
def pos(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "checkout.db")
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(jwt_secret="s" * 48, tax_bp=0)
    app = create_app(settings)
    with transaction(app.state.engine) as db:
        assert seed(db, lambda _: PASSWORD)
    with transaction(app.state.engine) as db:
        assert not seed(db)
    with TestClient(app) as client:
        yield Counter(client, settings)
    app.state.engine.dispose()


def test_walkthrough(pos):
    assert len(pos.products) == 10
    assert pos.get("/products?q=காபி&category=Drinks")[0]["name"] == "Coffee"
    assert pos.get("/inventory?low=true")[0]["name"] == "Bajji"
    before = pos.balances()
    draft = pos.draft([pos.item("Tea", 1)])
    url = ROOT + "/bills/" + draft["id"]
    edit = {"version": 1, "items": pos.items}
    changed = pos.client.patch(url, headers=pos.cash, json=edit).json()
    assert changed["version"] == 2
    assert pos.client.patch(url, headers=pos.cash, json=edit).status_code == 409
    preview = pos.preview(changed)
    assert preview["total_paise"] == 7400
    assert pos.balances() == before
    assert pos.get("/reports/sales", pos.owner)["bill_count"] == 0
    assert pos.client.get(url + "/invoice", headers=pos.cash).status_code == 404
    response = pos.confirm(preview)
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt["status"] == "CONFIRMED" and receipt["tender"] == "UPI"
    assert {i["name"]: i["line_paise"] for i in receipt["items"]} == {
        "Tea": 2400,
        "Coffee": 2000,
        "Vadai": 3000,
    }
    assert pos.confirm(preview).json() == receipt
    assert pos.confirm(preview, "different").status_code == 409
    assert pos.confirm(pos.preview()).status_code == 409
    after = pos.balances()
    assert {k: v - after[k] for k, v in before.items() if v != after[k]} == {
        "Milk": 260,
        "Sugar": 30,
        "Tea powder": 6,
        "Coffee powder": 5,
        "Vadai": 3,
    }
    assert len([r for r in pos.get("/inventory/movements") if r["bill_id"]]) == 5
    assert pos.get("/reports/sales", pos.owner)["total_paise"] == 7400
    assert pos.get("/bills") == [receipt]
    with transaction(pos.engine) as db:
        db.execute(update(Product).values(price=999, name=Product.name + " changed"))
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "ConfirmBill", AuditLog.outcome == "ALLOW")
            )
            == 1
        )
    assert pos.get("/bills/" + draft["id"]) == receipt
    invoice = pos.client.get(url + "/invoice", headers=pos.owner)
    assert "₹74.00" in invoice.text and "changed" not in invoice.text


def test_boundaries(pos):
    p = pos.preview()
    assert pos.confirm(p, auth=pos.manager).status_code == 404
    url = ROOT + "/bills/" + p["id"]
    assert (
        pos.client.patch(
            url, headers=pos.manager, json={"items": pos.items, "version": 1}
        ).status_code
        == 403
    )
    for patch, code in [
        ({"price": 1}, 422),
        ({"discount_bp": 501}, 403),
        ({"items": []}, 422),
        ({"items": pos.items * 2}, 422),
    ]:
        assert (
            pos.client.post(
                ROOT + "/bills", headers=pos.cash, json={"items": pos.items, **patch}
            ).status_code
            == code
        )
    confirm = ROOT + "/actions/" + p["action_id"] + "/confirm"
    assert (
        pos.client.post(confirm, headers=pos.cash, json={"confirm": True}).status_code
        == 422
    )
    assert (
        pos.client.post(
            confirm,
            headers=pos.cash | {"Idempotency-Key": "a"},
            json={"confirm": False},
        ).status_code
        == 422
    )
    assert pos.client.delete(url + "?version=1", headers=pos.cash).status_code == 204
    assert pos.confirm(p).status_code == 409
    expired = pos.preview()
    with transaction(pos.engine) as db:
        db.execute(update(Pending).values(expires=1))
    assert pos.confirm(expired).status_code == 410
    pos.client.post(ROOT + "/shifts/current/end", headers=pos.cash)
    assert (
        pos.client.post(
            ROOT + "/bills", headers=pos.cash, json={"items": pos.items}
        ).status_code
        == 403
    )


def test_revalidation(pos):
    before = pos.balances()
    p = pos.preview()
    with transaction(pos.engine) as db:
        db.execute(update(Product).where(Product.name == "Tea").values(price=1300))
    assert pos.confirm(p).status_code == 409
    changed = pos.client.patch(
        ROOT + "/bills/" + p["id"],
        headers=pos.cash,
        json={"items": pos.items, "version": 1},
    ).json()
    assert changed["total_paise"] == 7600
    assert pos.confirm(p).status_code == 409
    p = pos.preview(changed)
    with transaction(pos.engine) as db:
        db.execute(update(Recipe).values(quantity=Recipe.quantity + 1))
    assert pos.confirm(p).status_code == 409
    assert before == pos.balances()


def test_rounding(pos):
    with transaction(pos.engine) as db:
        db.execute(update(Product).where(Product.name == "Tea").values(price=1010))
    pos.settings.tax_bp = 5000
    b = pos.draft([pos.item("Tea", 1)], 500)
    assert (b["discount_paise"], b["tax_paise"], b["total_paise"]) == (51, 480, 1439)
    assert pos.confirm(pos.preview(b, "Card")).json()["total_paise"] == 1439
    assert pos.draft(discount=1500, auth=pos.manager)["discount_paise"] == 1053


def test_rollback_after_payment_insert(pos):
    p = pos.preview()
    before = pos.balances()

    def fail(*args):
        raise RuntimeError("injected failure")

    event.listen(Payment, "after_insert", fail)
    try:
        assert pos.confirm(p).status_code == 500
    finally:
        event.remove(Payment, "after_insert", fail)
    assert before == pos.balances()
    with transaction(pos.engine) as db:
        assert db.get(Bill, p["id"]).status == "DRAFT"
        assert not db.get(Pending, p["action_id"]).consumed
        assert not db.scalar(select(Payment))
        assert not db.scalar(select(Movement).where(Movement.bill_id.is_not(None)))
        assert (
            db.scalar(select(AuditLog).where(AuditLog.action == "ConfirmBill")).outcome
            == "ROLLED_BACK"
        )
    assert pos.confirm(p).status_code == 200


@pytest.mark.parametrize("race", ["retry", "new-key", "last-units"])
def test_concurrent(pos, race):
    with transaction(pos.engine) as db:
        db.execute(
            update(Ingredient).where(Ingredient.name == "Vadai").values(balance=3)
        )
    p = pos.preview()
    other = pos.preview() if race == "last-units" else p
    barrier = Barrier(2)

    # Hold both physical connections immediately before they compete for the write lock.
    connections = set()

    def synchronize(conn, cursor, statement, parameters, context, executemany):
        if statement == "BEGIN IMMEDIATE":
            connections.add(id(conn.connection.driver_connection))
            barrier.wait(timeout=10)

    event.listen(pos.engine, "before_cursor_execute", synchronize)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(
                    pos.confirm,
                    [p, other],
                    ["same", "same" if race == "retry" else "second"],
                )
            )
    finally:
        event.remove(pos.engine, "before_cursor_execute", synchronize)
    assert len(connections) == 2
    assert sorted(r.status_code for r in responses) == (
        [200, 200] if race == "retry" else [200, 409]
    )
    if race == "retry":
        assert responses[0].json() == responses[1].json()
    assert pos.balances()["Vadai"] == 0
    assert pos.balances()["Milk"] == 19740
    with transaction(pos.engine) as db:
        assert db.scalar(select(func.count()).select_from(Payment)) == 1


def test_catalog_and_units(pos):
    stock = {
        "name": "Flour",
        "unit": "kg",
        "opening": "1.25",
        "minimum": "0.01",
        "confirm": True,
    }
    assert (
        pos.client.post(ROOT + "/inventory", headers=pos.cash, json=stock).status_code
        == 403
    )
    ing = pos.client.post(ROOT + "/inventory", headers=pos.manager, json=stock).json()
    assert ing["balance"] == 1250 and ing["minimum"] == 10 and ing["unit"] == "g"
    recipe = [{"ingredient_id": ing["id"], "quantity": "0.025", "unit": "kg"}]
    data = {
        "name": "<Bun>",
        "aliases": ["Plain bun"],
        "category": "Snacks",
        "recipe": recipe,
        "price_paise": 2500,
        "confirm": True,
    }
    url = ROOT + "/products"
    assert pos.client.post(url, headers=pos.manager, json=data).status_code == 403
    response = pos.client.post(url, headers=pos.owner, json=data)
    assert response.status_code == 201, response.text
    key = response.json()["id"]
    assert pos.get("/products?q=plain")[0]["recipe"][0]["quantity"] == 25
    url += "/" + key
    for bad in ({"unit": "l"}, {"quantity": "0.0001"}, {"ingredient_id": "other"}):
        invalid = data | {"recipe": [recipe[0] | bad]}
        assert pos.client.put(url, headers=pos.owner, json=invalid).status_code == 422
    b = pos.draft([{"product_id": key, "quantity": 2}])
    assert pos.confirm(pos.preview(b, "Cash")).status_code == 200
    assert pos.balances()["Flour"] == 1200
    receipt = pos.client.get(ROOT + "/bills/" + b["id"] + "/invoice", headers=pos.cash)
    assert "&lt;Bun&gt;" in receipt.text and "<Bun>" not in receipt.text
    assert (
        pos.client.put(
            url, headers=pos.owner, json=data | {"available": False}
        ).status_code
        == 200
    )
    assert (
        pos.client.post(
            ROOT + "/bills",
            headers=pos.cash,
            json={"items": [{"product_id": key, "quantity": 2}]},
        ).status_code
        == 409
    )


def test_isolation(pos):
    p = pos.preview()
    credentials = {"shop_code": "else", "username": "other", "password": PASSWORD}
    assert (
        pos.client.post(
            ROOT + "/shops", json=credentials | {"shop_name": "Other"}
        ).status_code
        == 201
    )
    other = {
        "Authorization": "Bearer "
        + pos.client.post(ROOT + "/auth/login", json=credentials).json()["access_token"]
    }
    assert pos.client.post(ROOT + "/shifts", headers=other).status_code == 201
    assert pos.get("/products", other) == []
    assert (
        pos.client.post(
            ROOT + "/bills", headers=other, json={"items": pos.items}
        ).status_code
        == 409
    )
    assert pos.confirm(p, auth=other).status_code == 404
    assert pos.confirm(p).status_code == 200
    assert pos.get("/reports/sales", other)["total_paise"] == 0
    assert (
        pos.client.get(
            ROOT + "/bills/" + p["id"] + "/invoice", headers=other
        ).status_code
        == 404
    )
    assert pos.get("/reports/sales", pos.manager)["total_paise"] == 7400
    assert pos.get("/bills", pos.login("cashier")) == []


def test_stock_conflict_and_tax_change(pos):
    p = pos.preview(pos.draft([pos.item("Tea", 1), pos.item("Bajji", 5)]))
    before = pos.balances()
    denied = pos.confirm(p)
    assert denied.status_code == 409 and "Insufficient" in denied.json()["message"]
    assert pos.balances() == before
    p = pos.preview()
    pos.settings.tax_bp = 500
    assert pos.confirm(p).status_code == 409
    assert pos.get("/bills") == []


def test_two_previews_race(pos):
    draft = pos.draft()
    a = pos.preview(draft, "Cash")
    b = pos.preview(draft, "UPI")
    barrier = Barrier(2)

    def submit(p):
        barrier.wait(timeout=10)
        return pos.confirm(p, p["action_id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, [a, b]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert pos.balances()["Milk"] == 19740
    assert len(pos.get("/bills")) == 1
