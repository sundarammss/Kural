"""Support deferred tender and branch credit entries."""

import sqlalchemy as sa
from alembic import op

revision = "bce014ac9221"
down_revision = "71972414d75a"


def checkout_tables(credit: bool) -> None:
    # SQLite requires rebuilding both sides of the payments -> actions FK.
    op.drop_index("ix_pending_actions_bill_id", table_name="pending_actions")
    op.drop_index("ix_pending_actions_expires", table_name="pending_actions")
    op.rename_table("pending_actions", "prior_actions")
    op.rename_table("payments", "prior_payments")
    methods = "('Cash','UPI','Card','Credit')" if credit else "('Cash','UPI','Card')"
    op.create_table(
        "pending_actions",
        sa.Column("bill_id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("tender", sa.String(), nullable=False),
        *([sa.Column("customer", sa.String())] if credit else []),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("expires", sa.Integer(), nullable=False),
        sa.Column("consumed", sa.Boolean(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("id", sa.String(), nullable=False),
        sa.CheckConstraint("tender IN " + methods),
        sa.ForeignKeyConstraint(
            ["bill_id"],
            ["bills.id"],
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["employee_sessions.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("pending_actions", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_pending_actions_bill_id"), ["bill_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_pending_actions_expires"), ["expires"], unique=False
        )

    op.create_table(
        "payments",
        sa.Column("bill_id", sa.String(), nullable=False),
        sa.Column("action_id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("tender", sa.String(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(), nullable=False),
        sa.CheckConstraint("amount>=0 AND tender IN " + methods),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["pending_actions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["bill_id"],
            ["bills.id"],
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["employee_sessions.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("action_id"),
        sa.UniqueConstraint("bill_id"),
        sa.UniqueConstraint("session_id", "key"),
    )

    cols = "bill_id,session_id,version,tender,digest,expires,consumed,origin,id"
    op.execute(f"INSERT INTO pending_actions ({cols}) SELECT {cols} FROM prior_actions")
    op.execute("INSERT INTO payments SELECT * FROM prior_payments")
    op.drop_table("prior_payments")
    op.drop_table("prior_actions")


def upgrade() -> None:
    checkout_tables(True)
    op.create_table(
        "credit_entries",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "branch_id", sa.String(), sa.ForeignKey("branches.id"), nullable=False
        ),
        sa.Column("customer", sa.String(), nullable=False),
        sa.Column("account", sa.String(), nullable=False),
        sa.Column("bill_id", sa.String(), unique=True),
        sa.Column(
            "session_id",
            sa.String(),
            sa.ForeignKey("employee_sessions.id"),
            nullable=False,
        ),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("occurred", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["branch_id", "bill_id"], ["bills.branch_id", "bills.id"]
        ),
        sa.UniqueConstraint("session_id", "key"),
        sa.CheckConstraint("delta != 0 AND (bill_id IS NULL OR delta > 0)"),
    )
    op.create_index(
        "credit_accounts", "credit_entries", ["branch_id", "account", "occurred"]
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM credit_entries) OR EXISTS(SELECT 1 FROM pending_actions WHERE tender='Credit')"
        )
    ):
        raise RuntimeError("Cannot downgrade with credit history or previews")
    op.drop_table("credit_entries")
    checkout_tables(False)
