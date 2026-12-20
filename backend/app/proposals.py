"""Apply one validated turn inside the caller's short, authenticated transaction."""

from dataclasses import dataclass
from typing import Literal
from unicodedata import normalize

from pydantic import Field, model_validator
from rapidfuzz.fuzz import ratio
from sqlalchemy.orm import Session

from app import billing, catalog, sales
from app.authorization import Actor, Target, VoiceProof, require
from app.contracts import Input
from app.core import Failure, Settings
from app.identity import Json, current


class Request(Input):
    action: Literal[
        "add_item",
        "set_quantity",
        "remove_item",
        "check_stock",
        "get_sales",
        "export_report",
        "get_price",
        "current_bill",
    ]
    product: str = Field(default="", max_length=100)
    quantity: int = Field(default=1, gt=0, le=999)

    @model_validator(mode="after")
    def shape(self) -> "Request":
        allowed = {"action"}
        if self.action in {"add_item", "set_quantity"}:
            allowed.add("quantity")
            if "quantity" not in self.model_fields_set:
                raise ValueError("Missing quantity")
        if self.action in {
            "add_item",
            "get_price",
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
    return " ".join(normalize("NFC", name).casefold().split())


def match(name: str, rows: list[Json]) -> Json:
    key = clean(name)
    matches = []
    for row in rows:
        score = max(
            ratio(key, clean(alias)) for alias in [row["name"], *row.get("aliases", [])]
        )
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
    proof: VoiceProof,
    calls: list[Request],
    previous: DraftRef | None,
) -> Json:
    if not 1 <= len(calls) <= settings.max_tool_calls:
        raise Failure(422, "Repeat a shorter command.")
    db.info["voice_context"] = (command, proof)
    e = actor.employee
    require(db, actor, "Transcribe", Target.employee(e))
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
    first = calls[0]
    if len(calls) > 1 and any(
        c.action not in {"add_item", "set_quantity", "remove_item"} for c in calls
    ):
        raise Failure(422, "Ask for one operation at a time.")
    if first.action == "get_sales":
        return {"sales": sales.summary(db, actor, None)}
    if first.action == "check_stock":
        return {"stock": match(first.product, catalog.inventory(db, actor))}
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
            return {"draft": billing.serialize(db, bill), "last": last}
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
    return {"draft": draft, "last": last}
