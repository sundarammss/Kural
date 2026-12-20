"""Synthetic tea-stall catalog and opening movements."""

from time import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alias, Branch, Ingredient, Movement, Product, Recipe

FOOD = ["Vadai", "Samosa", "Bajji", "Bun Butter Jam", "Biscuits"]
STOCK = {
    "Milk": ("ml", 20000, 2000),
    "Sugar": ("g", 5000, 1000),
    "Tea powder": ("g", 2000, 500),
    "Coffee powder": ("g", 500, 100),
    "Ginger": ("g", 300, 100),
    **{name: ("piece", 50 if name != "Bajji" else 4, 5) for name in FOOD},
}
MENU = [
    ("Tea", 12, "டீ|chai|தேநீர்", {"Milk": 80, "Sugar": 10, "Tea powder": 3}),
    ("Coffee", 20, "காபி|kaapi|kapi", {"Milk": 100, "Sugar": 10, "Coffee powder": 5}),
    (
        "Ginger Tea",
        15,
        "இஞ்சி டீ|inji tea",
        {"Milk": 80, "Sugar": 10, "Tea powder": 3, "Ginger": 4},
    ),
    ("Black Tea", 10, "கருப்பு டீ|karuppu tea", {"Tea powder": 3, "Sugar": 10}),
    ("Milk", 15, "பால்|paal", {"Milk": 150}),
    ("Vadai", 10, "வடை|vada|vadai", {"Vadai": 1}),
    ("Samosa", 15, "சமோசா|samosa", {"Samosa": 1}),
    ("Bajji", 10, "பஜ்ஜி|baji", {"Bajji": 1}),
    ("Bun Butter Jam", 25, "பன் பட்டர் ஜாம்|bun jam", {"Bun Butter Jam": 1}),
    ("Biscuits", 10, "பிஸ்கட்|biscuit", {"Biscuits": 1}),
]


def seed_catalog(db: Session, shop_id: str) -> bool:
    branch = db.scalars(
        select(Branch.id).where(Branch.shop_id == shop_id, Branch.name == "Main")
    ).one()
    if db.scalar(select(Product.id).where(Product.branch_id == branch)) or db.scalar(
        select(Ingredient.id).where(Ingredient.branch_id == branch)
    ):
        return False
    stock = {}
    for name, (unit, n, minimum) in STOCK.items():
        i = Ingredient(
            name=name, unit=unit, balance=n, minimum=minimum, branch_id=branch
        )
        db.add(i)
        db.flush()
        stock[name] = i.id
        db.add(
            Movement(
                ingredient_id=i.id, branch_id=branch, delta=n, occurred=int(time())
            )
        )
    for name, price, aliases, parts in MENU:
        product = Product(
            name=name,
            price=price * 100,
            branch_id=branch,
            category="Snacks" if name in FOOD else "Drinks",
        )
        db.add(product)
        db.flush()
        for alias in aliases.split("|"):
            db.add(Alias(product_id=product.id, name=alias))
        for label, qty in parts.items():
            db.add(
                Recipe(
                    branch_id=branch,
                    product_id=product.id,
                    ingredient_id=stock[label],
                    quantity=qty,
                )
            )
    return True
