"""Branch catalog and recipe maintenance. Quantities persist in base units."""

import re
from decimal import Decimal
from time import time
from typing import Annotated, Literal

from pydantic import Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.authorization import Actor, Target, require
from app.contracts import Input
from app.core import Failure
from app.identity import Json, current, iso
from app.models import (
    Alias,
    Bill,
    Ingredient,
    Movement,
    Product,
    Recipe,
    StockChange,
    uid,
)

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Unit = Literal["piece", "g", "kg", "ml", "l"]


class StockInput(Input):
    name: Name
    unit: Unit
    opening: Name
    minimum: Name
    confirm: Literal[True]


class Component(Input):
    ingredient_id: Name
    quantity: Name
    unit: Unit


class ProductInput(Input):
    name: Name
    category: Name
    price_paise: int = Field(gt=0, le=100000000)
    available: bool = True
    aliases: list[Name] = Field(default_factory=list, max_length=30)
    recipe: list[Component] = Field(min_length=1, max_length=50)
    confirm: Literal[True]


def convert(value: str, unit: str) -> tuple[str, int]:

    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,3})?", value):
        raise Failure(422, "Invalid base quantity")
    base, factor = {"l": ("ml", 1000), "kg": ("g", 1000)}.get(unit, (unit, 1))
    n = Decimal(value) * factor
    if n != n.to_integral_value() or n > 1000000000:
        raise Failure(422, "Use whole base units within range")
    return base, int(n)


def target(actor: Actor, kind: str, key: str) -> Target:
    return Target(kind, key, actor.employee.shop_id, actor.employee.branch_id)


def add_stock(db: Session, actor: Actor, data: StockInput) -> Json:
    key = uid()
    require(
        db,
        actor,
        "ManageInventory",
        target(actor, "Inventory", key),
        confirmed=data.confirm,
    )
    unit, balance = convert(data.opening, data.unit)
    _, minimum = convert(data.minimum, data.unit)
    ingredient = Ingredient(
        id=key,
        branch_id=actor.employee.branch_id,
        name=data.name,
        unit=unit,
        balance=balance,
        minimum=minimum,
    )
    db.add(ingredient)
    db.flush()
    if balance:
        db.add(
            Movement(
                branch_id=ingredient.branch_id,
                ingredient_id=key,
                delta=balance,
                occurred=int(time()),
            )
        )
    return stock_row(ingredient)


def stock_row(i: Ingredient) -> Json:
    return {
        "id": i.id,
        "name": i.name,
        "unit": i.unit,
        "balance": i.balance,
        "minimum": i.minimum,
        "low": i.balance <= i.minimum,
    }


def inventory(db: Session, actor: Actor, q: str = "", low: bool = False) -> list[Json]:
    branch = actor.employee.branch_id
    require(db, actor, "ViewStock", target(actor, "Inventory", branch))
    return [
        stock_row(i)
        for i in db.scalars(
            select(Ingredient)
            .where(Ingredient.branch_id == branch)
            .order_by(Ingredient.name)
        )
        if q.casefold() in i.name.casefold() and (not low or i.balance <= i.minimum)
    ]


def movements(db: Session, actor: Actor, ingredient_id: str | None) -> list[Json]:
    branch = actor.employee.branch_id
    require(db, actor, "ViewStock", target(actor, "Inventory", branch))
    query = select(Movement).where(Movement.branch_id == branch)
    if actor.employee.role == "CASHIER":
        shift = current(db, actor)
        if not shift:
            raise Failure(403, "Start a shift first")
        query = query.join(Bill, Movement.bill_id == Bill.id).where(
            Bill.shift_id == shift.id, Bill.employee_id == actor.employee.id
        )
    if ingredient_id:
        query = query.where(Movement.ingredient_id == ingredient_id)
    return [
        {
            "id": r.id,
            "ingredient_id": r.ingredient_id,
            "bill_id": r.bill_id,
            "delta": r.delta,
            "occurred": iso(r.occurred),
        }
        for r in db.scalars(
            query.order_by(Movement.occurred.desc(), Movement.id.desc()).limit(100)
        )
    ]


def save(db: Session, actor: Actor, data: ProductInput, key: str | None = None) -> Json:
    branch = actor.employee.branch_id
    resource = target(actor, "Product", key or uid())
    for action in ("ManageProducts", "ManageRecipes"):
        require(db, actor, action, resource, confirmed=data.confirm)
    if key:
        product = db.scalar(
            select(Product).where(Product.id == key, Product.branch_id == branch)
        )
        if not product:
            raise Failure(404, "Unknown product")
        for table in (Alias, Recipe):
            db.execute(delete(table).where(table.product_id == key))
    else:
        product = Product(id=resource.id, branch_id=branch)
        db.add(product)
    product.name = data.name
    product.category = data.category
    product.price = data.price_paise
    product.available = data.available
    db.flush()
    for alias in {name.casefold() for name in data.aliases}:
        db.add(Alias(product_id=product.id, name=alias))
    for part in data.recipe:
        ing = db.get(Ingredient, part.ingredient_id)
        unit, n = convert(part.quantity, part.unit)
        if not ing or ing.branch_id != branch or ing.unit != unit or not n:
            raise Failure(422, "Invalid recipe ingredient or unit")
        db.add(
            Recipe(
                branch_id=branch,
                product_id=product.id,
                ingredient_id=ing.id,
                quantity=n,
            )
        )
    db.flush()
    return {"id": product.id}


def products(
    db: Session, actor: Actor, q: str = "", category: str | None = None
) -> list[Json]:
    branch = actor.employee.branch_id
    require(db, actor, "ViewProducts", target(actor, "Product", branch))
    items: dict[str, Json] = {
        p.id: {
            "id": p.id,
            "name": p.name,
            "price_paise": p.price,
            "category": p.category,
            "available": p.available,
            "aliases": [],
            "recipe": [],
        }
        for p in db.scalars(
            select(Product).where(Product.branch_id == branch).order_by(Product.name)
        )
    }
    for alias in db.scalars(
        select(Alias)
        .join(Product)
        .where(Product.branch_id == branch)
        .order_by(Alias.name)
    ):
        items[alias.product_id]["aliases"].append(alias.name)
    for r in db.scalars(select(Recipe).where(Recipe.branch_id == branch)):
        items[r.product_id]["recipe"].append(
            {"ingredient_id": r.ingredient_id, "quantity": r.quantity}
        )
    return [
        p
        for p in items.values()
        if (not category or p["category"] == category)
        and any(q.casefold() in name.casefold() for name in [p["name"], *p["aliases"]])
    ]


class ConfirmStock(Input):
    confirm: Literal[True]


def prepare_stock(
    db: Session,
    actor: Actor,
    existing: Json | None,
    name: str,
    unit: Unit,
    quantity: str,
    minimum: str,
    ttl: int,
) -> Json:
    branch = actor.employee.branch_id
    require(db, actor, "PrepareInventory", target(actor, "Inventory", branch))
    shift = current(db, actor)
    if not shift:
        raise Failure(403, "Start a shift first")
    base, delta = convert(quantity, unit)
    _, threshold = convert(minimum, unit)
    opening = 0
    if existing:
        if base != existing["unit"] or not delta:
            raise Failure(
                422, f"Give a positive amount compatible with {existing['unit']}."
            )
        name = existing["name"]
        opening = existing["balance"]
        threshold = existing["minimum"]
    elif any(r["name"].casefold() == name.casefold() for r in inventory(db, actor)):
        raise Failure(409, "Item exists. Ask to add stock instead.")
    if opening + delta > 1_000_000_000:
        raise Failure(422, "Stock limit exceeded")
    change = StockChange(
        branch_id=branch,
        shift_id=shift.id,
        ingredient_id=existing["id"] if existing else None,
        name=name,
        unit=base,
        opening=opening,
        delta=delta,
        minimum=threshold,
        expires=int(time()) + ttl,
    )
    db.add(change)
    db.flush()
    return {
        "id": change.id,
        "create": existing is None,
        "name": name,
        "unit": base,
        "opening": opening,
        "delta": delta,
        "minimum": threshold,
        "balance": opening + delta,
    }


def confirm_stock(db: Session, actor: Actor, key: str) -> Json:
    # The request transaction holds SQLite's writer lock through the movement and consumption.
    change = db.get(StockChange, key)
    shift = current(db, actor)
    if (
        not change
        or change.branch_id != actor.employee.branch_id
        or not shift
        or change.shift_id != shift.id
    ):
        raise Failure(404, "Inventory preview unavailable")
    require(
        db,
        actor,
        "ManageInventory",
        target(actor, "Inventory", change.ingredient_id or key),
        confirmed=True,
    )
    if change.consumed:
        return {
            "name": change.name,
            "unit": change.unit,
            "balance": change.opening + change.delta,
        }
    if change.expires <= int(time()):
        raise Failure(409, "Preview expired. Repeat the stock request.")
    if change.ingredient_id:
        item = db.get(Ingredient, change.ingredient_id)
        if not item or (
            item.branch_id,
            item.name,
            item.unit,
            item.balance,
            item.minimum,
        ) != (
            change.branch_id,
            change.name,
            change.unit,
            change.opening,
            change.minimum,
        ):
            raise Failure(409, "Stock changed. Request a fresh preview.")
        item.balance += change.delta
        db.add(
            Movement(
                branch_id=item.branch_id,
                ingredient_id=item.id,
                delta=change.delta,
                occurred=int(time()),
            )
        )
    else:
        if any(
            r["name"].casefold() == change.name.casefold() for r in inventory(db, actor)
        ):
            raise Failure(409, "Item already exists. Check inventory.")
        add_stock(
            db,
            actor,
            StockInput.model_validate(
                {
                    "name": change.name,
                    "unit": change.unit,
                    "opening": str(change.delta),
                    "minimum": str(change.minimum),
                    "confirm": True,
                }
            ),
        )
    change.consumed = True
    return {
        "name": change.name,
        "unit": change.unit,
        "balance": change.opening + change.delta,
    }
