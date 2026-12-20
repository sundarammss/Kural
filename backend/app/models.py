from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def uid() -> str:
    return uuid4().hex


class Base(DeclarativeBase):
    pass


class Record(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)


class Shop(Record):
    __tablename__ = "shops"
    name: Mapped[str]
    code: Mapped[str] = mapped_column(unique=True)
    demo: Mapped[bool] = mapped_column(default=False)


class Branch(Record):
    __tablename__ = "branches"
    shop_id: Mapped[str] = mapped_column(ForeignKey("shops.id"))
    name: Mapped[str]
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "name"),
    )


class Employee(Record):
    __tablename__ = "employees"
    shop_id: Mapped[str]
    branch_id: Mapped[str]
    username: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (
        UniqueConstraint("shop_id", "username"),
        ForeignKeyConstraint(
            ["shop_id", "branch_id"], ["branches.shop_id", "branches.id"]
        ),
        CheckConstraint("role IN ('OWNER','MANAGER','CASHIER')"),
    )


class LoginSession(Record):
    __tablename__ = "employee_sessions"
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    device_id: Mapped[str] = mapped_column(default=uid)
    issued: Mapped[int]
    expires: Mapped[int]
    revoked: Mapped[int | None]
    __table_args__ = (
        UniqueConstraint("employee_id", "id"),
        CheckConstraint("expires > issued"),
    )


class Shift(Record):
    __tablename__ = "shifts"
    employee_id: Mapped[str]
    session_id: Mapped[str]
    started: Mapped[int]
    ended: Mapped[int | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["employee_id", "session_id"],
            ["employee_sessions.employee_id", "employee_sessions.id"],
        ),
        Index(
            "one_open_shift",
            "employee_id",
            unique=True,
            sqlite_where=text("ended IS NULL"),
        ),
        CheckConstraint("ended IS NULL OR ended >= started"),
    )


class AuditLog(Record):
    __tablename__ = "audit_logs"
    shop_id: Mapped[str] = mapped_column(ForeignKey("shops.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    request_id: Mapped[str] = mapped_column(index=True)
    occurred_us: Mapped[int]
    action: Mapped[str]
    resource_type: Mapped[str]
    resource_id: Mapped[str]
    channel: Mapped[str]
    outcome: Mapped[str]
    reason: Mapped[str]
    policy_version: Mapped[str]
    __table_args__ = (
        Index("audit_shop_time", "shop_id", "occurred_us", "id"),
        CheckConstraint("outcome IN ('ALLOW','DENY','ROLLED_BACK')"),
    )


class Grant(Record):
    __tablename__ = "step_up_grants"
    session_id: Mapped[str] = mapped_column(
        ForeignKey("employee_sessions.id"), index=True
    )
    action: Mapped[str]
    resource_id: Mapped[str]
    expires: Mapped[int]
    used: Mapped[bool] = mapped_column(default=False)


class BranchRecord(Record):
    __abstract__ = True
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id"))


class Product(BranchRecord):
    __tablename__ = "products"
    name: Mapped[str]
    category: Mapped[str]
    price: Mapped[int]
    available: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (
        UniqueConstraint("branch_id", "name"),
        UniqueConstraint("branch_id", "id"),
        CheckConstraint("price BETWEEN 1 AND 100000000"),
    )


class Alias(Record):
    __tablename__ = "product_aliases"
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"), index=True)
    name: Mapped[str]
    __table_args__ = (UniqueConstraint("product_id", "name"),)


class Ingredient(BranchRecord):
    __tablename__ = "ingredients"
    name: Mapped[str]
    unit: Mapped[str]
    balance: Mapped[int]
    minimum: Mapped[int]
    __table_args__ = (
        UniqueConstraint("branch_id", "name"),
        UniqueConstraint("branch_id", "id"),
        CheckConstraint("unit IN ('ml','g','piece')"),
        CheckConstraint("balance >= 0 AND minimum >= 0"),
    )


def scoped_fk(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["branch_id", column], [table + ".branch_id", table + ".id"]
    )


class Recipe(BranchRecord):
    __tablename__ = "recipe_items"
    product_id: Mapped[str]
    ingredient_id: Mapped[str]
    quantity: Mapped[int]
    __table_args__ = (
        scoped_fk("product_id", "products"),
        scoped_fk("ingredient_id", "ingredients"),
        UniqueConstraint("product_id", "ingredient_id"),
        CheckConstraint("quantity > 0"),
    )


class Bill(BranchRecord):
    __tablename__ = "bills"
    shop_id: Mapped[str]
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    shift_id: Mapped[str] = mapped_column(ForeignKey("shifts.id"))
    version: Mapped[int]
    status: Mapped[str]
    discount_bp: Mapped[int]
    tax_bp: Mapped[int]
    subtotal: Mapped[int]
    discount: Mapped[int]
    tax: Mapped[int]
    total: Mapped[int]
    created: Mapped[int]
    confirmed: Mapped[int | None]
    shop_name: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "branch_id"], ["branches.shop_id", "branches.id"]
        ),
        UniqueConstraint("branch_id", "id"),
        Index("shop_sales", "shop_id", "status", "confirmed"),
        Index("shift_bills", "shift_id", "status"),
        CheckConstraint("status IN ('DRAFT','CONFIRMED','ABANDONED')"),
        CheckConstraint(
            "version>0 AND discount_bp BETWEEN 0 AND 1500 AND tax_bp BETWEEN 0 AND 10000"
        ),
        CheckConstraint(
            "total=subtotal-discount+tax AND total>=0 AND discount>=0 AND tax>=0"
        ),
    )


class Line(BranchRecord):
    __tablename__ = "bill_items"
    bill_id: Mapped[str]
    product_id: Mapped[str]
    name: Mapped[str]
    price: Mapped[int]
    quantity: Mapped[int]
    __table_args__ = (
        scoped_fk("bill_id", "bills"),
        scoped_fk("product_id", "products"),
        UniqueConstraint("bill_id", "product_id"),
        CheckConstraint("quantity>0 AND price>0"),
    )


class Movement(BranchRecord):
    __tablename__ = "inventory_movements"
    bill_id: Mapped[str | None]
    ingredient_id: Mapped[str]
    delta: Mapped[int]
    occurred: Mapped[int]
    __table_args__ = (
        scoped_fk("bill_id", "bills"),
        scoped_fk("ingredient_id", "ingredients"),
        UniqueConstraint("bill_id", "ingredient_id"),
        Index("movement_history", "branch_id", "occurred"),
        CheckConstraint("delta!=0"),
    )


class Pending(Record):
    __tablename__ = "pending_actions"
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("employee_sessions.id"))
    version: Mapped[int]
    tender: Mapped[str]
    customer: Mapped[str | None]
    digest: Mapped[str]
    expires: Mapped[int] = mapped_column(index=True)
    consumed: Mapped[bool] = mapped_column(default=False)
    origin: Mapped[str] = mapped_column(default="REST")
    __table_args__ = (CheckConstraint("tender IN ('Cash','UPI','Card','Credit')"),)


class Payment(Record):
    __tablename__ = "payments"
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id"), unique=True)
    action_id: Mapped[str] = mapped_column(
        ForeignKey("pending_actions.id"), unique=True
    )
    session_id: Mapped[str] = mapped_column(ForeignKey("employee_sessions.id"))
    key: Mapped[str]
    tender: Mapped[str]
    amount: Mapped[int]
    __table_args__ = (
        UniqueConstraint("session_id", "key"),
        CheckConstraint("amount>=0 AND tender IN ('Cash','UPI','Card','Credit')"),
    )


class VoiceProfile(Record):
    __tablename__ = "voice_profiles"
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), unique=True)
    model: Mapped[str]
    key_version: Mapped[str]
    ciphertext: Mapped[bytes]
    created: Mapped[int]


class VoiceCommand(Record):
    __tablename__ = "voice_commands"
    session_id: Mapped[str] = mapped_column(ForeignKey("employee_sessions.id"))
    command_id: Mapped[str]
    __table_args__ = (UniqueConstraint("session_id", "command_id"),)


class CreditEntry(BranchRecord):
    __tablename__ = "credit_entries"
    customer: Mapped[str]
    account: Mapped[str]
    bill_id: Mapped[str | None]
    session_id: Mapped[str] = mapped_column(ForeignKey("employee_sessions.id"))
    key: Mapped[str]
    delta: Mapped[int]
    occurred: Mapped[int]
    __table_args__ = (
        scoped_fk("bill_id", "bills"),
        UniqueConstraint("bill_id"),
        UniqueConstraint("session_id", "key"),
        Index("credit_accounts", "branch_id", "account", "occurred"),
        CheckConstraint("delta != 0 AND (bill_id IS NULL OR delta > 0)"),
    )


class StockChange(BranchRecord):
    __tablename__ = "stock_changes"
    shift_id: Mapped[str] = mapped_column(ForeignKey("shifts.id"))
    ingredient_id: Mapped[str | None]
    name: Mapped[str]
    unit: Mapped[str]
    opening: Mapped[int]
    delta: Mapped[int]
    minimum: Mapped[int]
    expires: Mapped[int]
    consumed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        scoped_fk("ingredient_id", "ingredients"),
        CheckConstraint("delta>=0 AND opening>=0 AND minimum>=0"),
    )
