"""Separate Telegram presentation and allow independently rounded targets."""

import sqlalchemy as sa
from alembic import op

from nutrium.storage import Json

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "telegram_sessions",
        sa.Column("owner", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("chat", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("screen", Json, nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
    )
    with op.batch_alter_table("model_costs") as batch:
        batch.add_column(sa.Column("owner", sa.BigInteger(), nullable=True))
        batch.create_foreign_key(
            "fk_model_costs_owner", "accounts", ["owner"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_model_costs_owner", ["owner"])
    op.execute(
        """
        INSERT INTO telegram_sessions (owner, chat, screen, message_id, revision)
        SELECT id, id, screen, message_id, revision FROM accounts
        """
    )
    op.add_column("jobs", sa.Column("created", sa.DateTime(timezone=True)))
    op.execute("UPDATE jobs SET created = due")
    with op.batch_alter_table("jobs") as batch:
        batch.alter_column("created", existing_type=sa.DateTime(timezone=True), nullable=False)
    with op.batch_alter_table("accounts") as batch:
        batch.drop_column("screen")
        batch.drop_column("message_id")
        batch.drop_column("revision")
    with op.batch_alter_table("target_versions") as batch:
        batch.drop_constraint("exact_target_energy", type_="check")
        batch.create_check_constraint(
            "consistent_target_energy",
            "abs(kcal - (4 * protein + 9 * fat + 4 * carbs)) <= 15 AND kcal > 0 "
            "AND protein >= 0 AND fat >= 0 AND carbs >= 0",
        )


def downgrade():
    raise RuntimeError("Restore the pre-upgrade backup to roll back this data migration.")
