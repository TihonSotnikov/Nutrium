"""Persist explicitly configured pilot limits."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "pilot_limits",
        sa.Column("name", sa.String(32), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.CheckConstraint("value >= 0", name="nonnegative_pilot_limit"),
    )


def downgrade():
    op.drop_table("pilot_limits")
