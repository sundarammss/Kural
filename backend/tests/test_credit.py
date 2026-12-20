"""Real migrations, SQLite, checkout and Cedar. Only the agent transport is mocked."""

import httpx2
import pytest
from test_agent import settings, stream, turn
from test_checkout import ROOT
from test_checkout import pos as pos  # noqa: PLC0414 - shared checkout fixture

from app.agent import RouterAgent
from app.core import Failure
from app.proposals import DraftRef, Request


def sale(pos, qty, name, key):
    draft = pos.draft([pos.item("Vadai", qty)], auth=pos.owner)
    r = pos.client.post(
        ROOT + "/bills/" + draft["id"] + "/preview",
        headers=pos.owner,
        json={"version": draft["version"], "tender": "Credit", "customer": name},
    )
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["customer"] == name.strip()
    receipt = pos.confirm(preview, key, pos.owner)
    assert receipt.status_code == 200, receipt.text
    assert pos.confirm(preview, key, pos.owner).json() == receipt.json()
    return receipt.json()


def test_credit_sale_and_repayment(pos):
    initial = pos.balances()
    sale(pos, 1, "Kumar", "a")
    sale(pos, 2, " kumar ", "b")
    assert pos.balances()["Vadai"] == initial["Vadai"] - 3
    ledger = pos.get("/credit?customer=KUMAR", pos.owner)
    assert ledger["due_paise"] == 3000
    assert len(ledger["entries"]) == 2
    due = turn(pos, [Request(action="get_due", customer="Kumar")], headers=pos.manager)
    assert due["due"]["due_paise"] == 3000

    def repay(key, amount):
        return pos.client.post(
            ROOT + "/credit",
            headers={**pos.owner, "Idempotency-Key": key},
            json={
                "customer": "Kumar",
                "amount_paise": amount,
                "kind": "repayment",
                "confirm": True,
            },
        )

    assert repay("paid", 1000).json()["due_paise"] == 2000
    assert repay("paid", 1000).json()["due_paise"] == 2000
    assert repay("paid", 2000).status_code == 409
    assert repay("too-much", 2001).status_code == 422
    assert pos.get("/credit", pos.owner)["accounts"] == [
        {"customer": "Kumar", "due_paise": 2000}
    ]
    report = turn(pos, [Request(action="get_sales")], headers=pos.owner)["sales"]
    assert (report["average_paise"], report["credit_paise"], report["total_paise"]) == (
        1500,
        3000,
        3000,
    )
    item = turn(
        pos, [Request(action="get_item_sales", product="vada")], headers=pos.manager
    )
    assert item["performance"] == {"name": "Vadai", "gross_paise": 3000, "units": 3}
    assert pos.get("/reports/sales")["products"] == []
    assert pos.balances()["Vadai"] == initial["Vadai"] - 3


def test_credit_boundaries(pos):
    assert pos.client.get(ROOT + "/credit", headers=pos.cash).status_code == 403
    with pytest.raises(Failure, match="Access denied"):
        turn(pos, [Request(action="get_due", customer="Kumar")])
    for auth, name, status in [(pos.owner, " ", 422), (pos.cash, "Kumar", 403)]:
        b = pos.draft(auth=auth)
        r = pos.client.post(
            ROOT + "/bills/" + b["id"] + "/preview",
            headers=auth,
            json={"version": b["version"], "tender": "Credit", "customer": name},
        )
        assert r.status_code == status
    charge = turn(
        pos,
        [Request(action="charge_credit", customer="Kumar", rupees=10)],
        headers=pos.owner,
    )
    assert charge["charge"]["amount_paise"] == 1000
    assert pos.get("/credit", pos.owner)["accounts"] == []
    assert (
        pos.client.post(
            ROOT + "/credit",
            headers={**pos.owner, "Idempotency-Key": "test"},
            json={
                "customer": "Kumar",
                "kind": "charge",
                "amount_paise": 1000,
                "confirm": False,
            },
        ).status_code
        == 422
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_due", {"customer": "Kumar"}),
        ("credit_bill", {"customer": "Kumar"}),
        ("charge_credit", {"customer": "Kumar", "rupees": 20}),
        ("get_item_sales", {"product": "tea"}),
        (
            "credit_order",
            {"customer": "Kumar", "items": [{"product": "coffee", "quantity": 1}]},
        ),
    ],
)
async def test_agent_credit_tools(pos, tool, args):
    agent = RouterAgent(
        settings(), httpx2.MockTransport(lambda req: stream([(tool, args)]))
    )
    calls = await agent.interpret(
        "actor", "tea performance" if tool == "get_item_sales" else "Kumar credit"
    )
    previous = None
    if tool == "credit_bill":
        b = pos.draft(auth=pos.owner)
        previous = DraftRef(b["id"], b["version"], None)
    result = turn(pos, calls, previous, pos.owner)
    if tool in {"credit_bill", "credit_order"}:
        assert result["credit"]["customer"] == "Kumar"
        assert result["draft"]["status"] == "DRAFT"
    assert pos.get("/credit", pos.owner)["accounts"] == []


def test_failed_credit_sale_rolls_back(pos):
    draft = pos.draft([pos.item("Bajji", 5)], auth=pos.owner)
    p = pos.client.post(
        ROOT + "/bills/" + draft["id"] + "/preview",
        headers=pos.owner,
        json={"version": draft["version"], "tender": "Credit", "customer": "Kumar"},
    ).json()
    assert pos.confirm(p, auth=pos.owner).status_code == 409
    assert pos.get("/credit", pos.owner)["accounts"] == []


def test_upgrade_preserves_payments(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.core import Settings, database, transaction
    from scripts.container_start import populate

    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = database(url)
    with transaction(engine) as db:
        populate(
            db,
            Settings(jwt_secret="x" * 48, database_url=url, tax_bp=0),
            "test-counter-123",
        )
    command.downgrade(config, "71972414d75a")
    command.upgrade(config, "head")
    with transaction(engine) as db:
        assert not db.execute(text("pragma foreign_key_check")).all()
        assert db.execute(
            text(
                "select count(*),sum(amount) from payments join pending_actions on pending_actions.id=payments.action_id"
            )
        ).one() == (4, 26300)
    engine.dispose()


@pytest.mark.asyncio
async def test_no_ordinary_sale_for_misclassified_credit():
    agent = RouterAgent(
        settings(),
        httpx2.MockTransport(
            lambda req: stream([("add_item", {"product": "coffee", "quantity": 1})])
        ),
    )
    with pytest.raises(Failure):
        await agent.interpret("actor", "add coffee to Kumar's credit")
