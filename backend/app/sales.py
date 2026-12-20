"""Cedar-scoped sale history, daily reports and printable receipt views."""

from datetime import date, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.authorization import Actor, Target, require
from app.billing import find, resource, serialize
from app.core import Failure
from app.identity import Json, current
from app.models import Bill, Line, Payment

IST = ZoneInfo("Asia/Kolkata")


def scope(db: Session, actor: Actor) -> Select[tuple[Bill]]:
    e = actor.employee
    query = select(Bill).where(Bill.shop_id == e.shop_id, Bill.status == "CONFIRMED")
    if e.role == "OWNER":
        require(
            db, actor, "ShopSales", Target("Report", e.shop_id, e.shop_id, e.branch_id)
        )
    elif e.role == "MANAGER":
        require(
            db,
            actor,
            "BranchSales",
            Target("Report", e.branch_id, e.shop_id, e.branch_id),
        )
        query = query.where(Bill.branch_id == e.branch_id)
    else:
        shift = current(db, actor)
        shift_id = shift.id if shift else None
        require(
            db,
            actor,
            "ShiftSales",
            Target(
                "Report", shift_id or "missing", e.shop_id, e.branch_id, e.id, shift_id
            ),
        )
        query = query.where(Bill.shift_id == shift_id, Bill.employee_id == e.id)
    return query


def history(db: Session, actor: Actor) -> list[Json]:
    rows = db.scalars(
        scope(db, actor).order_by(Bill.confirmed.desc(), Bill.id.desc()).limit(50)
    )
    return [serialize(db, b) for b in rows]


def summary(db: Session, actor: Actor, day: date | None) -> Json:
    day = day or datetime.now(IST).date()
    if day == date.max:
        raise Failure(422, "Invalid date")
    start = datetime.combine(day, datetime.min.time(), IST)
    end = start + timedelta(days=1)
    sales = (
        scope(db, actor)
        .where(
            Bill.confirmed >= int(start.timestamp()),
            Bill.confirmed < int(end.timestamp()),
        )
        .subquery()
    )
    count, total = db.execute(
        select(func.count(), func.coalesce(func.sum(sales.c.total), 0)).select_from(
            sales
        )
    ).one()
    products = db.execute(
        select(
            Line.product_id,
            Line.name,
            func.sum(Line.quantity),
            func.sum(Line.quantity * Line.price),
        )
        .join(sales, Line.bill_id == sales.c.id)
        .group_by(Line.product_id, Line.name)
        .order_by(func.sum(Line.quantity).desc(), Line.name)
    )
    credit_total = (
        db.scalar(
            select(func.sum(Payment.amount))
            .join(sales, Payment.bill_id == sales.c.id)
            .where(Payment.tender == "Credit")
        )
        or 0
    )
    return {
        "date": day.isoformat(),
        "bill_count": count,
        "total_paise": total,
        "average_paise": (total + count // 2) // count if count else 0,
        "credit_paise": credit_total,
        "products": [
            {"id": pid, "name": name, "units": units, "gross_paise": gross}
            for pid, name, units, gross in products
        ],
    }


def get(db: Session, actor: Actor, key: str, *, invoice: bool = False) -> Json:
    b = (
        db.scalar(scope(db, actor).where(Bill.id == key))
        if invoice
        else find(db, actor, key)
    )
    if not b:
        raise Failure(404, "Bill unavailable")
    if not invoice:
        if b.status == "DRAFT":
            require(db, actor, "ModifyDraft", resource(b))
        elif not db.scalar(scope(db, actor).where(Bill.id == key)):
            raise Failure(404, "Bill unavailable")
    return serialize(db, b)


def money(n: int) -> str:
    return f"₹{n // 100}.{n % 100:02d}"


def receipt(db: Session, actor: Actor, key: str) -> str:
    b = get(db, actor, key, invoice=True)
    rows = "".join(
        f"<tr><td>{escape(i['name'])}</td><td>{i['quantity']} × {money(i['price_paise'])}</td><td>{money(i['line_paise'])}</td></tr>"
        for i in b["items"]
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Receipt {b["id"]}</title>
    <style>body{{font:14px system-ui;max-width:360px;margin:1rem auto}}table{{width:100%;text-align:right}}td:first-child{{text-align:left}}td{{padding:5px 0}}@media print{{button{{display:none}}}}</style>
    <h2>{escape(b["shop_name"])}</h2>Invoice {b["id"]}<p>{datetime.fromisoformat(b["confirmed_at"]).astimezone(IST):%d %b %Y %H:%M IST}</p>
    <table>{rows}</table><hr>Subtotal {money(b["subtotal_paise"])}<br>Discount −{money(b["discount_paise"])}<br>Tax {money(b["tax_paise"])}
    <h3>Total {money(b["total_paise"])}</h3>{("On credit · " + escape(b["customer"])) if b["customer"] else ("Recorded tender · " + b["tender"])}<p><button onclick="window.print()">Print receipt</button></p></html>"""
