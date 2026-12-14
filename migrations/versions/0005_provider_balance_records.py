"""Preserve shared provider balances and idempotency independently of accounts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"


def upgrade():
    # A legacy UUID was account-scoped. Do not silently reinterpret conflicting
    # operations as one operation if historical data contains a collision.
    if (
        op.get_bind()
        .execute(
            sa.text("""
        SELECT key FROM records WHERE kind = 'admin_nodul_op'
        GROUP BY key HAVING COUNT(DISTINCT data) > 1 LIMIT 1
    """)
        )
        .first()
    ):
        raise RuntimeError("Conflicting historical provider operation identifiers require review.")
    op.create_table(
        "provider_balance_records",
        sa.Column("kind", sa.String(24), primary_key=True),
        sa.Column("key", sa.String(180), primary_key=True),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
    )
    # The previous reader selected the latest row across all administrators.
    # Retain that effective value and timestamps, including the counter anchor.
    # Leave original rows intact; account deletion still removes those rows.
    op.execute("""
        INSERT INTO provider_balance_records (kind, key, created, data)
        SELECT kind, key, created, data FROM (
            SELECT kind, key, created, data,
                   ROW_NUMBER() OVER (PARTITION BY kind, key ORDER BY created DESC, id DESC) AS rank
            FROM records
            WHERE kind IN ('admin_balance', 'admin_nodul_balance', 'admin_nodul_op')
        ) AS historical WHERE rank = 1
    """)


def downgrade():
    raise RuntimeError(
        "A downgrade would lose shared balance updates; use a compatible forward fix."
    )
