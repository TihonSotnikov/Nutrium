"""Import the effective legacy closed-pilot allowlist exactly once."""

import sqlalchemy as sa
from alembic import op

from nutrium.config import Settings

revision = "0006"
down_revision = "0005"


def upgrade():
    settings = Settings()
    ids = settings.legacy_tester_ids
    if not settings.synthetic and settings.pilot:
        if not settings.administrator_ids:
            raise RuntimeError("Set ADMIN_IDS before migrating the real pilot.")
        if (
            not ids
            and op.get_bind().execute(sa.text("SELECT 1 FROM telegram_sessions LIMIT 1")).first()
        ):
            raise RuntimeError(
                "The existing pilot requires its complete effective ALLOWLIST for migration."
            )
    table = op.create_table(
        "pilot_testers",
        sa.Column("chat", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.CheckConstraint("chat > 0 AND chat < 4503599627370496", name="valid_tester_chat"),
    )
    if ids:
        op.bulk_insert(table, [{"chat": chat} for chat in sorted(ids)])


def downgrade():
    raise RuntimeError("A downgrade would lose new tester grants; use a compatible forward fix.")
