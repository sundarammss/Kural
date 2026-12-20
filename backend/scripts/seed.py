"""Synthetic demo shop. Never reset passwords or add users to existing shops."""

import argparse
from collections.abc import Callable
from getpass import getpass

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import Login, Register
from app.core import DatabaseSettings, database, transaction
from app.identity import HASH, bootstrap
from app.models import Employee, Shop
from scripts.tea_stall import seed_catalog


def seed(db: Session, prompt: Callable[[str], str] = getpass) -> bool:
    shop = db.scalar(select(Shop).where(Shop.code == "kural"))
    if shop:
        if not shop.demo:
            raise ValueError("Shop code kural is already in use")
        return seed_catalog(db, shop.id)
    owner = bootstrap(
        db,
        Register(
            shop_code="kural",
            shop_name="Kural Tea Stall",
            username="owner",
            password=SecretStr(prompt("Owner password (10+ characters): ")),
        ),
        demo=True,
    )
    for name in ("manager", "cashier"):
        data = Login(
            shop_code="kural",
            username=name,
            password=SecretStr(prompt(f"{name} password (10+ characters): ")),
        )
        db.add(
            Employee(
                username=name,
                shop_id=owner.shop_id,
                branch_id=owner.branch_id,
                role=name.upper(),
                password_hash=HASH.hash(data.password.get_secret_value()),
            )
        )
    return seed_catalog(db, owner.shop_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", required=True, action="store_true")
    parser.parse_args()
    try:
        with transaction(database(DatabaseSettings().database_url)) as db:
            created = seed(db)
    except ValueError:
        raise SystemExit(
            "Check password lengths and availability of the kural shop code"
        ) from None
    print("Created Kural Tea Stall" if created else "Demo shop exists, skipped")
