"""Checkout runs entirely inside the caller's BEGIN IMMEDIATE transaction."""

import json
from collections import Counter
from hashlib import sha256
from time import time
from typing import Literal

from pydantic import Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import credit
from app.authorization import Actor, Target, require
from app.contracts import Input
from app.core import Failure, Settings
from app.identity import Json, current, iso
from app.models import (
    Bill,
    CreditEntry,
    Ingredient,
    Line,
    Movement,
    Payment,
    Pending,
    Product,
    Recipe,
    Shop,
    uid,
)


class Item(Input):
    product_id: str = Field(min_length=1, max_length=64)
    quantity: int = Field(gt=0, le=999)


class Draft(Input):
    items: list[Item] = Field(min_length=1, max_length=100)
    discount_bp: int = Field(default=0, ge=0, le=10000)


class Edit(Draft):
    version: int = Field(ge=1)


class Preview(Input):
    version: int = Field(ge=1)
    tender: Literal["Cash", "UPI", "Card", "Credit"]
    customer: str | None = Field(default=None, max_length=80)


class Confirm(Input):
    confirm: Literal[True]


def totals(subtotal: int, discount_bp: int, tax_bp: int) -> tuple[int, int, int]:
    discount = (subtotal * discount_bp + 5000) // 10000
    tax = ((subtotal - discount) * tax_bp + 5000) // 10000
    return discount, tax, subtotal - discount + tax


def resource(b: Bill, discount: int | None = None) -> Target:
    return Target(
        "Bill",
        b.id,
        b.shop_id,
        b.branch_id,
        b.employee_id,
        b.shift_id,
        b.status,
        b.discount_bp if discount is None else discount,
    )


def find(db: Session, actor: Actor, key: str) -> Bill:
    bill = db.scalar(
        select(Bill).where(
            Bill.id == key,
            Bill.shop_id == actor.employee.shop_id,
            Bill.branch_id == actor.employee.branch_id,
        )
    )
    if not bill:
        raise Failure(404, "Bill unavailable")
    return bill


def check_version(b: Bill, version: int) -> None:
    if b.status != "DRAFT" or b.version != version:
        raise Failure(409, "Refresh this draft")


def lines(db: Session, b: Bill) -> list[Line]:
    return list(
        db.scalars(select(Line).where(Line.bill_id == b.id).order_by(Line.product_id))
    )


def serialize(db: Session, b: Bill) -> Json:
    payment = db.scalar(select(Payment).where(Payment.bill_id == b.id))
    return {
        "id": b.id,
        "shop_name": b.shop_name,
        "status": b.status,
        "version": b.version,
        "discount_bp": b.discount_bp,
        "tax_bp": b.tax_bp,
        "subtotal_paise": b.subtotal,
        "discount_paise": b.discount,
        "tax_paise": b.tax,
        "total_paise": b.total,
        "created_at": iso(b.created),
        "confirmed_at": iso(b.confirmed) if b.confirmed else None,
        "tender": payment.tender if payment else None,
        "customer": db.scalar(
            select(CreditEntry.customer).where(CreditEntry.bill_id == b.id)
        )
        if payment and payment.tender == "Credit"
        else None,
        "items": [
            {
                "product_id": r.product_id,
                "name": r.name,
                "quantity": r.quantity,
                "price_paise": r.price,
                "line_paise": r.price * r.quantity,
            }
            for r in lines(db, b)
        ],
    }


def product(db: Session, b: Bill, key: str) -> Product:
    p = db.get(Product, key)
    if not p or p.branch_id != b.branch_id or not p.available:
        raise Failure(409, "Product unavailable")
    return p


def save(
    db: Session,
    actor: Actor,
    data: Draft,
    settings: Settings,
    bill_id: str | None = None,
) -> Json:
    e = actor.employee
    if bill_id is not None:
        if not isinstance(data, Edit):
            raise Failure(422, "Version required")
        b = find(db, actor, bill_id)
        check_version(b, data.version)
        require(db, actor, "ModifyDraft", resource(b, data.discount_bp))
    else:
        draft_id = uid()
        require(
            db,
            actor,
            "CreateDraft",
            Target("Bill", draft_id, e.shop_id, e.branch_id, discount_bp=0),
        )
        shift = current(db, actor)
        if not shift:
            raise Failure(403, "Start a shift first")
        b = Bill(
            id=draft_id,
            branch_id=e.branch_id,
            employee_id=e.id,
            shop_id=e.shop_id,
            shift_id=shift.id,
            status="DRAFT",
            version=0,
            discount_bp=0,
            created=int(time()),
        )

    if data.discount_bp != b.discount_bp:
        require(db, actor, "Discount", resource(b, data.discount_bp))
    if len({i.product_id for i in data.items}) != len(data.items):
        raise Failure(422, "Combine duplicate product lines")
    rows = []
    for item in data.items:
        p = product(db, b, item.product_id)
        rows.append(
            Line(
                branch_id=b.branch_id,
                bill_id=b.id,
                product_id=p.id,
                name=p.name,
                price=p.price,
                quantity=item.quantity,
            )
        )
    shop = db.get(Shop, b.shop_id)
    if not shop:
        raise Failure(404, "Shop unavailable")
    b.shop_name = shop.name
    b.version += 1
    b.tax_bp = settings.tax_bp
    b.discount_bp = data.discount_bp
    b.subtotal = sum(r.quantity * r.price for r in rows)
    b.discount, b.tax, b.total = totals(b.subtotal, b.discount_bp, b.tax_bp)
    if bill_id is not None:
        db.execute(delete(Line).where(Line.bill_id == b.id))
    db.add(b)
    db.flush()
    db.add_all(rows)
    return serialize(db, b)


def abandon(db: Session, actor: Actor, key: str, version: int) -> None:
    b = find(db, actor, key)
    check_version(b, version)
    require(db, actor, "ModifyDraft", resource(b))
    b.status = "ABANDONED"
    b.version += 1


def quote(
    db: Session, b: Bill, tender: str, settings: Settings, customer: str | None = None
) -> tuple[str, Counter[str]]:
    requirements: Counter[str] = Counter()
    details = []
    subtotal = 0
    for row in lines(db, b):
        p = product(db, b, row.product_id)
        if p.price != row.price or p.name != row.name:
            raise Failure(409, "Product changed. Reprice the draft")
        parts = list(
            db.scalars(
                select(Recipe)
                .where(Recipe.product_id == p.id)
                .order_by(Recipe.ingredient_id)
            )
        )
        if not parts:
            raise Failure(409, "Missing recipe")
        for part in parts:
            requirements[part.ingredient_id] += part.quantity * row.quantity
            details.append(
                (p.id, row.quantity, p.name, p.price, part.ingredient_id, part.quantity)
            )
        subtotal += row.quantity * p.price
    amounts = totals(subtotal, b.discount_bp, settings.tax_bp)
    if (
        not details
        or subtotal != b.subtotal
        or b.tax_bp != settings.tax_bp
        or amounts != (b.discount, b.tax, b.total)
    ):
        raise Failure(409, "Totals changed. Reprice the draft")
    payload = [
        b.id,
        b.version,
        b.shop_name,
        b.discount_bp,
        b.tax_bp,
        amounts,
        tender,
        details,
    ]
    if customer:
        payload.append(customer)
    return sha256(json.dumps(payload).encode()).hexdigest(), requirements


def preview(
    db: Session, actor: Actor, key: str, data: Preview, settings: Settings
) -> Json:
    b = find(db, actor, key)
    check_version(b, data.version)
    require(db, actor, "ModifyDraft", resource(b))
    customer = None
    if data.tender == "Credit":
        credit.authorize(db, actor)
        customer = credit.name(data.customer or "")
    elif data.customer is not None:
        raise Failure(422, "Customer only applies to credit")
    digest, _ = quote(db, b, data.tender, settings, customer)
    action = Pending(
        id=uid(),
        bill_id=b.id,
        session_id=actor.session.id,
        version=b.version,
        tender=data.tender,
        customer=customer,
        digest=digest,
        expires=min(
            actor.session.expires, int(time()) + settings.pending_action_ttl_seconds
        ),
    )
    db.add(action)
    return {
        **serialize(db, b),
        "action_id": action.id,
        "expires_at": iso(action.expires),
        "tender": data.tender,
        "customer": customer,
    }


def deduct(db: Session, b: Bill, needs: Counter[str], now: int) -> None:
    for ingredient_id, quantity in sorted(needs.items()):
        changed = db.scalar(
            update(Ingredient)
            .where(
                Ingredient.id == ingredient_id,
                Ingredient.branch_id == b.branch_id,
                Ingredient.balance >= quantity,
            )
            .values(balance=Ingredient.balance - quantity)
            .returning(Ingredient.id)
        )
        if not changed:
            raise Failure(409, "Insufficient stock")
        db.add(
            Movement(
                branch_id=b.branch_id,
                bill_id=b.id,
                ingredient_id=ingredient_id,
                delta=-quantity,
                occurred=now,
            )
        )


def confirm(
    db: Session,
    actor: Actor,
    action_id: str,
    key: str,
    data: Confirm,
    settings: Settings,
) -> Json:
    session = actor.session.id
    action = db.scalar(
        select(Pending).where(Pending.id == action_id, Pending.session_id == session)
    )
    if not action:
        raise Failure(404, "Action unavailable")
    b = find(db, actor, action.bill_id)
    existing = db.scalar(
        select(Payment).where(Payment.session_id == session, Payment.key == key)
    )
    if existing:
        if existing.action_id != action_id or existing.bill_id != b.id:
            raise Failure(409, "Key already used")
        require(
            db,
            actor,
            "ShiftSales",
            Target("Report", b.id, b.shop_id, b.branch_id, b.employee_id, b.shift_id),
        )
        return serialize(db, b)
    if action.consumed:
        raise Failure(409, "Action already consumed")
    now = int(time())
    if action.expires <= now:
        raise Failure(410, "Preview expired")
    check_version(b, action.version)
    require(db, actor, "ConfirmBill", resource(b), confirmed=data.confirm)
    digest, needs = quote(db, b, action.tender, settings, action.customer)
    if digest != action.digest:
        raise Failure(409, "Review changed order")
    changed = db.scalar(
        update(Bill)
        .where(Bill.id == b.id, Bill.version == action.version, Bill.status == "DRAFT")
        .values(status="CONFIRMED", confirmed=now, version=Bill.version + 1)
        .returning(Bill.id)
    )
    if not changed:
        raise Failure(409, "Draft changed")
    if action.tender == "Credit":
        credit.record(db, actor, action.customer or "", b.total, key, b.id)
    deduct(db, b, needs, now)
    action.consumed = True
    db.add(
        Payment(
            bill_id=b.id,
            session_id=session,
            key=key,
            action_id=action.id,
            tender=action.tender,
            amount=b.total,
        )
    )
    db.flush()
    db.refresh(b)
    return serialize(db, b)
