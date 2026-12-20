"""Apply one validated turn inside the caller's short, authenticated transaction."""

from dataclasses import dataclass
from typing import Literal
from unicodedata import normalize

from pydantic import Field, model_validator
from rapidfuzz.fuzz import ratio
from sqlalchemy.orm import Session

from app import billing, catalog, credit, sales
from app.authorization import Actor, FreeTurn, Target, VoiceProof, require
from app.contracts import Input
from app.core import Failure, Settings
from app.identity import Json, current


class Request(Input):
    action: Literal[
        "add_item",
        "set_quantity",
        "remove_item",
        "check_stock",
        "low_stock",
        "add_stock",
        "create_inventory",
        "get_sales",
        "export_report",
        "get_price",
        "current_bill",
        "credit_bill",
        "get_due",
        "get_item_sales",
        "charge_credit",
    ]
    product: str = Field(default="", max_length=100)
    customer: str = Field(default="", max_length=80)
    rupees: int = Field(default=0, gt=0, le=1_000_000)
    quantity: int = Field(default=1, gt=0, le=999)
    amount: str = Field(default="0", max_length=14)
    minimum: str = Field(default="0", max_length=14)
    unit: catalog.Unit = "piece"

    @model_validator(mode="after")
    def shape(self) -> "Request":
        allowed = {"action"}
        if self.action in {"add_stock", "create_inventory"}:
            allowed.update({"amount", "unit", "product"})
            if not self.product.strip() or "unit" not in self.model_fields_set:
                raise ValueError("Specify the inventory item and unit")
            if self.action == "create_inventory":
                allowed.add("minimum")
            elif "amount" not in self.model_fields_set:
                raise ValueError("Specify a stock quantity")
        if self.action in {"credit_bill", "get_due", "charge_credit"}:
            allowed.add("customer")
            if not self.customer.strip():
                raise ValueError("Specify the customer")
        if self.action == "charge_credit":
            allowed.add("rupees")
            if not self.rupees:
                raise ValueError("Missing amount")
        if self.action in {"add_item", "set_quantity"}:
            allowed.add("quantity")
            if "quantity" not in self.model_fields_set:
                raise ValueError("Missing quantity")
        if self.action in {
            "add_item",
            "get_price",
            "get_item_sales",
            "check_stock",
            "set_quantity",
            "remove_item",
        }:
            allowed.add("product")
            if not self.product.strip():
                raise ValueError("Missing product")
        if self.model_fields_set - allowed:
            raise ValueError("Unexpected arguments")
        return self


@dataclass(frozen=True)
class DraftRef:
    id: str
    version: int
    last: str | None


def clean(name: str) -> str:
    return " ".join(normalize("NFC", name).casefold().split()).strip(".,!?")


# Whole spoken names only. Always resolve against the authorized shop catalog.
PRONUNCIATIONS = (
    {
        "bajji",
        "baji",
        "budji",
        "bujji",
        "bhajji",
        "bhaji",
        "bajji's",
        "bajjis",
        "budjis",
        "பஜ்ஜி",
    },
    {"vadai", "vada", "vadais", "vadas", "wadai", "wada", "vaday", "வடை"},
    {"coffee", "coffees", "cofee", "koffee", "kaapi", "kapi", "காபி"},
    {"samosa", "samosas", "samosah", "samosaa", "சமோசா"},
    {"tea", "teas", "tee", "டீ"},
)


def match(name: str, rows: list[Json]) -> Json:
    key = clean(name)
    variants = next((group for group in PRONUNCIATIONS if key in group), set())
    matches = []
    for row in rows:
        names = {clean(alias) for alias in [row["name"], *row.get("aliases", [])]}
        score = max(ratio(key, alias) for alias in names)
        if score < 100 and variants.intersection(names):
            # Leave exact names first and keep close alternatives ambiguous.
            score = max(score, 95.0)
        matches.append((score, row))
    matches.sort(key=lambda item: item[0], reverse=True)
    if not matches or matches[0][0] < 75:
        raise Failure(422, "Unknown item. Repeat with the menu name.")
    best = matches[0][0]
    candidates = [
        r for score, r in matches if score == best or (best < 100 and best - score <= 8)
    ]
    if len(candidates) > 1 or best < 90:
        raise Failure(
            422,
            "Please clarify the item. Possible matches include "
            + ", ".join(r["name"] for r in candidates[:3]),
        )
    return candidates[0]


def apply(
    db: Session,
    actor: Actor,
    settings: Settings,
    command: str,
    proof: VoiceProof | FreeTurn,
    calls: list[Request],
    previous: DraftRef | None,
) -> Json:
    if not 1 <= len(calls) <= settings.max_tool_calls:
        raise Failure(422, "Repeat a shorter command.")
    db.info["voice_context"] = (command, proof)
    e = actor.employee
    require(
        db,
        actor,
        "FreeTranscribe" if isinstance(proof, FreeTurn) else "Transcribe",
        Target.employee(e),
    )
    if not current(db, actor):
        raise Failure(403, "Start a shift first")
    if any(c.action == "export_report" for c in calls):
        require(
            db,
            actor,
            "ExportReport",
            Target("Report", e.shop_id, e.shop_id, e.branch_id),
        )
        raise Failure(403, "Export requires manual approval")
    credit_calls = [c for c in calls if c.action == "credit_bill"]
    extra: Json = {}
    if credit_calls:
        if len(credit_calls) != 1 or any(
            c.action not in {"add_item", "credit_bill", "current_bill"} for c in calls
        ):
            raise Failure(422, "Specify one customer and one bill.")
        extra["credit"] = credit.due(db, actor, credit_calls[0].customer)
        calls = [c for c in calls if c.action == "add_item"] or [
            Request(action="current_bill")
        ]
    first = calls[0]
    if len(calls) > 1 and any(
        c.action not in {"add_item", "set_quantity", "remove_item"} for c in calls
    ):
        raise Failure(422, "Ask for one operation at a time.")
    if first.action in {"get_due", "charge_credit"}:
        account = credit.due(db, actor, first.customer)
        if first.action == "charge_credit":
            if previous:
                raise Failure(
                    422, "Use credit bill for the open order or finish it first."
                )
            return {"charge": {**account, "amount_paise": first.rupees * 100}}
        return {"due": account}
    if first.action == "get_item_sales":
        product = match(first.product, catalog.products(db, actor))
        report = sales.summary(db, actor, None)
        rows = [r for r in report["products"] if r["id"] == product["id"]]
        return {
            "performance": {
                "name": product["name"],
                "units": sum(r["units"] for r in rows),
                "gross_paise": sum(r["gross_paise"] for r in rows),
            }
        }
    if first.action == "get_sales":
        return {"sales": sales.summary(db, actor, None)}
    if first.action in {"add_stock", "create_inventory"}:
        item = None
        if first.action == "add_stock":
            item = match(first.product, catalog.inventory(db, actor))
        return {
            "stock_change": catalog.prepare_stock(
                db,
                actor,
                item,
                first.product.strip(),
                first.unit,
                first.amount,
                first.minimum,
                settings.pending_action_ttl_seconds,
            )
        }
    if first.action in {"low_stock", "check_stock"}:
        rows = catalog.inventory(db, actor)
        by_id = {row["id"]: row for row in rows}
        servings = []
        for product in catalog.products(db, actor):
            recipe = product["recipe"]
            if not product["available"] or not recipe:
                continue
            capacity = min(
                by_id[part["ingredient_id"]]["balance"] // part["quantity"]
                for part in recipe
            )
            limited = any(by_id[part["ingredient_id"]]["low"] for part in recipe)
            servings.append(
                {
                    "name": product["name"],
                    "aliases": product["aliases"],
                    "balance": capacity,
                    "unit": "servings",
                    "low": limited or not capacity,
                }
            )
        if first.action == "low_stock":
            return {
                "low_stock": [row for row in rows if row["low"]],
                "limited_products": [p for p in servings if p["low"]],
            }
        names = {clean(row["name"]) for row in rows}
        return {
            "stock": match(
                first.product,
                rows + [p for p in servings if clean(p["name"]) not in names],
            )
        }
    menu = catalog.products(db, actor)
    if first.action == "get_price":
        p = match(first.product, menu)
        return {"name": p["name"], "price_paise": p["price_paise"]}
    quantities: dict[str, int] = {}
    discount = 0
    last = None
    if previous:
        bill = billing.find(db, actor, previous.id)
        require(db, actor, "ModifyDraft", billing.resource(bill))
        billing.check_version(bill, previous.version)
        discount = bill.discount_bp
        quantities = {r.product_id: r.quantity for r in billing.lines(db, bill)}
        last = previous.last
        if first.action == "current_bill":
            return {"draft": billing.serialize(db, bill), "last": last, **extra}
    elif first.action == "current_bill":
        raise Failure(409, "No current voice draft")
    for call in calls:
        if call.action != "add_item" and clean(call.product) == "last":
            key = last
        else:
            key = match(call.product, menu)["id"]
        if not key or (call.action != "add_item" and key not in quantities):
            raise Failure(422, "Specify an existing draft item.")
        if call.action == "remove_item":
            del quantities[key]
            if last == key:
                last = None
        else:
            n = call.quantity + (
                quantities.get(key, 0) if call.action == "add_item" else 0
            )
            if n > 999:
                raise Failure(422, "Quantity exceeds 999")
            quantities[key] = n
            last = key
    if not 1 <= len(quantities) <= 100:
        raise Failure(422, "Keep 1 to 100 lines. Discard an empty draft manually.")
    items = [billing.Item(product_id=k, quantity=v) for k, v in quantities.items()]
    data: billing.Draft = (
        billing.Edit(items=items, discount_bp=discount, version=previous.version)
        if previous
        else billing.Draft(items=items)
    )
    draft = billing.save(db, actor, data, settings, previous.id if previous else None)
    return {"draft": draft, "last": last, **extra}
