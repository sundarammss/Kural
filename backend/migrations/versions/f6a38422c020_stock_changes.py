"""Bind an inventory preview to its originating employee shift."""

import sqlalchemy as sa
from alembic import op

revision = "f6a38422c020"
down_revision = "bce014ac9221"


def upgrade() -> None:
    op.create_table(
        "stock_changes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "branch_id", sa.String(), sa.ForeignKey("branches.id"), nullable=False
        ),
        sa.Column("shift_id", sa.String(), sa.ForeignKey("shifts.id"), nullable=False),
        sa.Column("ingredient_id", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("opening", sa.Integer(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("minimum", sa.Integer(), nullable=False),
        sa.Column("expires", sa.Integer(), nullable=False),
        sa.Column("consumed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["branch_id", "ingredient_id"], ["ingredients.branch_id", "ingredients.id"]
        ),
        sa.CheckConstraint("delta>=0 AND opening>=0 AND minimum>=0"),
    )


def downgrade() -> None:
    op.drop_table("stock_changes")
