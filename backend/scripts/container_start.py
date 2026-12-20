"""Container-only startup. First-run demo fixtures use normal checkout services."""

import os
import secrets
from typing import Literal

import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import billing, catalog, identity
from app.contracts import Login
from app.core import Settings, database, transaction
from app.models import Shop
from scripts.seed import seed

ORDERS: tuple[tuple[Literal["Cash", "UPI", "Card"], dict[str, int]], ...] = (
    ("Cash", {"Tea": 4, "Samosa": 2}),
    ("UPI", {"Ginger Tea": 2, "Biscuits": 1}),
    ("Card", {"Coffee": 3, "Bun Butter Jam": 1}),
    ("Cash", {"Black Tea": 2, "Vadai": 4}),
)


def populate(db: Session, settings: Settings, password: str) -> None:
    if db.scalar(select(Shop.id).limit(1)):
        return
    seed(db, lambda _: password)
    db.flush()
    login = Login(shop_code="kural", username="cashier", password=SecretStr(password))
    token = identity.login(db, settings, login)["access_token"]
    actor = identity.authenticate(db, settings, token)
    identity.shift(db, actor, start=True)
    menu = {item["name"]: item["id"] for item in catalog.products(db, actor)}
    for number, (tender, quantities) in enumerate(ORDERS):
        items = [
            billing.Item(product_id=menu[name], quantity=quantity)
            for name, quantity in quantities.items()
        ]
        draft = billing.save(db, actor, billing.Draft(items=items), settings)
        preview = billing.preview(
            db,
            actor,
            draft["id"],
            billing.Preview(version=draft["version"], tender=tender),
            settings,
        )
        billing.confirm(
            db,
            actor,
            preview["action_id"],
            f"demo-order-{number}",
            billing.Confirm(confirm=True),
            settings,
        )
    identity.logout(db, actor)


def main() -> None:
    mode = os.environ["KURAL_MODE"]
    if mode not in {"dev", "demo"}:
        raise SystemExit("Expected dev or demo")
    if not os.environ.get("JWT_SECRET"):
        os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
    settings = Settings()
    command.upgrade(Config("alembic.ini"), "head")
    if mode == "demo":
        engine = database(settings.database_url)
        with transaction(engine) as db:
            populate(db, settings, os.environ.pop("DEMO_PASSWORD"))
        engine.dispose()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=mode == "dev",
        reload_dirs=["app", "scripts"] if mode == "dev" else None,
    )


if __name__ == "__main__":
    main()
