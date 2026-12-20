"""Synthetic STT/model responses, real Strands, SQLite and Cedar."""

from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from sqlalchemy import select
from test_agent import settings, stream, turn
from test_checkout import ROOT
from test_checkout import pos as pos  # noqa: PLC0414 - shared checkout fixture

from app.agent import RouterAgent
from app.core import Failure, transaction
from app.models import StockChange
from app.proposals import Request


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args",
    [
        ("low_stock", {}),
        ("add_stock", {"product": "milk", "amount": "1.5", "unit": "l"}),
        (
            "create_inventory",
            {"product": "Cardamom", "unit": "kg", "amount": "1", "minimum": "0.2"},
        ),
        ("create_inventory", {"product": "Cups", "unit": "piece"}),
        ("get_due", {"customer": "Kumar"}),
    ],
)
async def test_tools(tool, args):
    model = RouterAgent(
        settings(), httpx2.MockTransport(lambda _: stream([(tool, args)]))
    )
    assert await model.interpret(
        "employee", "Kumar's credit" if tool == "get_due" else "inventory"
    ) == [Request.model_validate({"action": tool, **args})]


def prepare(pos, headers=None, **changes):
    args = {
        "action": "add_stock",
        "product": "Milk",
        "unit": "l",
        "amount": "1.25",
        **changes,
    }
    return turn(pos, [Request.model_validate(args)], headers=headers or pos.manager)[
        "stock_change"
    ]


def confirm(pos, proposal, headers=None):
    return pos.client.post(
        ROOT + "/inventory/changes/" + proposal["id"] + "/confirm",
        headers=headers or pos.manager,
        json={"confirm": True},
    )


def test_stock(pos):
    before = pos.balances()
    offer = prepare(pos)
    assert offer["delta"] == 1250 and before == pos.balances()
    assert confirm(pos, offer, pos.owner).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: confirm(pos, offer), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert pos.balances()["Milk"] == before["Milk"] + 1250
    assert (
        sum(r["delta"] == 1250 for r in pos.get("/inventory/movements", pos.manager))
        == 1
    )
    assert (
        turn(pos, [Request(action="check_stock", product="milk")])["stock"]["balance"]
        == before["Milk"] + 1250
    )
    assert (
        turn(pos, [Request(action="check_stock", product="tea")])["stock"]["unit"]
        == "servings"
    )


def test_new_inventory_and_low(pos):
    offer = prepare(
        pos,
        action="create_inventory",
        product="Cardamom",
        amount="0.1",
        minimum="0.2",
        unit="kg",
    )
    assert "Cardamom" not in pos.balances()
    assert confirm(pos, offer).status_code == 200
    assert pos.balances()["Cardamom"] == 100
    result = turn(pos, [Request(action="low_stock")])
    assert {"Bajji", "Cardamom"} <= {r["name"] for r in result["low_stock"]}
    assert "Bajji" in {r["name"] for r in result["limited_products"]}
    with pytest.raises(Failure):
        prepare(pos, action="create_inventory", product="cardamom")


def test_deny(pos):
    with pytest.raises(Failure):
        prepare(pos, pos.cash)
    with pytest.raises(Failure):
        prepare(pos, unit="kg")
    with pytest.raises(Failure):
        prepare(pos, amount="0")
    old = prepare(pos)
    assert confirm(pos, prepare(pos)).status_code == 200
    assert confirm(pos, old).status_code == 409
    expired = prepare(pos)
    with transaction(pos.engine) as db:
        db.scalar(
            select(StockChange).where(StockChange.id == expired["id"])
        ).expires = 0
    assert confirm(pos, expired).status_code == 409


@pytest.mark.asyncio
async def test_stock_cannot_be_routed_to_credit():
    agent = RouterAgent(
        settings(),
        httpx2.MockTransport(lambda _: stream([("get_due", {"customer": "Kumar"})])),
    )
    with pytest.raises(Failure):
        await agent.interpret("employee", "How much milk is left?")
