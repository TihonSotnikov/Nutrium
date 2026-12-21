"""Retire the old pilot report snapshots while retaining original diary data."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    records = sa.table("records", sa.column("kind"), sa.column("data", sa.JSON()))
    op.execute(
        records.delete().where(
            records.c.kind == "report", records.c.data["format"].as_integer().is_(None)
        )
    )
    op.execute(
        records.delete().where(
            records.c.kind == "mini_receipt",
            records.c.data["action"].as_string() == "report",
            records.c.data["result"]["format"].as_integer().is_(None),
        )
    )


def downgrade():
    # Only derived pilot reports were removed. The previous app can make new ones.
    pass
