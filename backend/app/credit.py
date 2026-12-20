"""Branch ledger. Only committed sales and explicitly confirmed entries affect dues."""

from time import time_ns
from typing import Literal
from unicodedata import normalize

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authorization import Actor, Target, require
from app.contracts import Input
from app.core import Failure
from app.identity import Json, iso
from app.models import CreditEntry as Entry


class Adjustment(Input):
    customer: str = Field(min_length=1, max_length=80)
    kind: Literal["charge", "repayment"]
    amount_paise: int = Field(gt=0, le=100_000_000)
    confirm: Literal[True]


def name(value: str) -> str:
    text = " ".join(normalize("NFC", value).split())
    if not 1 <= len(text) <= 80 or not any(ch.isalnum() for ch in text):
        raise Failure(422, "Enter a customer name or unique label")
    return text


def authorize(db: Session, actor: Actor, write: bool = False) -> None:
    e = actor.employee
    require(
        db,
        actor,
        "RecordCredit" if write else "ViewCredit",
        Target("Report", e.branch_id, e.shop_id, e.branch_id),
        confirmed=write,
    )


def balance(db: Session, actor: Actor, customer: str) -> int:
    return (
        db.scalar(
            select(func.sum(Entry.delta)).where(
                Entry.branch_id == actor.employee.branch_id,
                Entry.account == customer.casefold(),
            )
        )
        or 0
    )


def due(db: Session, actor: Actor, customer: str) -> Json:
    authorize(db, actor)
    customer = name(customer)
    return {"customer": customer, "due_paise": balance(db, actor, customer)}


def ledger(db: Session, actor: Actor, customer: str | None) -> Json:
    authorize(db, actor)
    branch = Entry.branch_id == actor.employee.branch_id
    if customer is not None:
        customer = name(customer)
        rows = db.scalars(
            select(Entry)
            .where(branch, Entry.account == customer.casefold())
            .order_by(Entry.occurred.desc())
        )
        return {
            "customer": customer,
            "due_paise": balance(db, actor, customer),
            "entries": [
                {
                    "id": r.id,
                    "bill_id": r.bill_id,
                    "delta_paise": r.delta,
                    "at": iso(r.occurred // 1_000_000),
                }
                for r in rows
            ],
        }
    accounts = db.execute(
        select(func.min(Entry.customer), func.sum(Entry.delta))
        .where(branch)
        .group_by(Entry.account)
        .order_by(func.sum(Entry.delta).desc(), Entry.account)
    )
    return {
        "accounts": [
            {"customer": customer_name, "due_paise": amount}
            for customer_name, amount in accounts
        ]
    }


def record(
    db: Session,
    actor: Actor,
    customer: str,
    delta: int,
    key: str,
    bill_id: str | None = None,
) -> Json:
    authorize(db, actor, True)
    customer = name(customer)
    key = ("bill:" if bill_id else "entry:") + key
    prior = db.scalar(
        select(Entry).where(Entry.session_id == actor.session.id, Entry.key == key)
    )
    if prior:
        if (prior.account, prior.delta, prior.bill_id) != (
            customer.casefold(),
            delta,
            bill_id,
        ):
            raise Failure(409, "Key already used")
    else:
        if not delta or (delta < 0 and -delta > balance(db, actor, customer)):
            raise Failure(422, "Amount exceeds balance or is zero")
        db.add(
            Entry(
                branch_id=actor.employee.branch_id,
                account=customer.casefold(),
                customer=customer,
                bill_id=bill_id,
                delta=delta,
                key=key,
                session_id=actor.session.id,
                occurred=time_ns() // 1_000,
            )
        )
        db.flush()
    return due(db, actor, customer)
