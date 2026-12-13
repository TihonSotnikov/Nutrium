"""Create Nutrium schema"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("generation", sa.String(length=32), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trial_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "profile",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column(
            "settings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("active_target", sa.String(length=32), nullable=True),
        sa.Column(
            "observation",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "screen",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "questionnaire",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "deletion_ledger",
        sa.Column("account_key", sa.String(length=64), nullable=False),
        sa.Column("cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operation", sa.String(length=12), nullable=False),
        sa.PrimaryKeyConstraint("account_key", "cutoff", "operation"),
    )
    op.create_table(
        "drafts",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_drafts_owner"), "drafts", ["owner"], unique=False)
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("generation", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("key", sa.String(length=180), nullable=False),
        sa.Column("due", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner", "generation", "kind", "key"),
    )
    op.create_index("ix_jobs_due", "jobs", ["status", "due"], unique=False)
    op.create_index(op.f("ix_jobs_owner"), "jobs", ["owner"], unique=False)
    op.create_table(
        "records",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("key", sa.String(length=180), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner", "kind", "key"),
    )
    op.create_index(op.f("ix_records_owner"), "records", ["owner"], unique=False)
    op.create_index("ix_records_retention", "records", ["kind", "created"], unique=False)
    op.create_table(
        "saved_meals",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column(
            "data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("uses", sa.Integer(), nullable=False),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_saved_meals_owner"), "saved_meals", ["owner"], unique=False)
    op.create_table(
        "target_versions",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("effective", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kcal", sa.Integer(), nullable=False),
        sa.Column("protein", sa.Integer(), nullable=False),
        sa.Column("fat", sa.Integer(), nullable=False),
        sa.Column("carbs", sa.Integer(), nullable=False),
        sa.Column(
            "details",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "kcal = 4 * protein + 9 * fat + 4 * carbs AND kcal > 0 AND protein >= 0 AND fat >= 0 AND carbs >= 0",
            name="exact_target_energy",
        ),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_target_versions_owner"), "target_versions", ["owner"], unique=False)
    op.create_table(
        "time_settings",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("effective", sa.DateTime(timezone=True), nullable=False),
        sa.Column("zone", sa.String(length=80), nullable=False),
        sa.Column("minute", sa.Integer(), nullable=False),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner", "effective"),
    )
    op.create_index(op.f("ix_time_settings_owner"), "time_settings", ["owner"], unique=False)
    op.create_table(
        "diary_days",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("label", sa.String(length=10), nullable=False),
        sa.Column("config", sa.String(length=32), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.Column(
            "historical_target",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=12), nullable=True),
        sa.Column(
            "prompt",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["config"], ["time_settings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner", "start"),
    )
    op.create_index("ix_days_owner_label", "diary_days", ["owner", "label"], unique=False)
    op.create_index(op.f("ix_diary_days_owner"), "diary_days", ["owner"], unique=False)
    op.create_table(
        "entries",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("day", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("confirmed", sa.DateTime(timezone=True), nullable=False),
        sa.Column("config", sa.String(length=32), nullable=False),
        sa.Column(
            "data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("owner", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["day"], ["diary_days.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_entries_day"), "entries", ["day"], unique=False)
    op.create_index(op.f("ix_entries_owner"), "entries", ["owner"], unique=False)
    op.create_index(
        "uq_day_measurement",
        "entries",
        ["owner", "day", "kind"],
        unique=True,
        postgresql_where=sa.text("kind IN ('weight', 'height')"),
        sqlite_where=sa.text("kind IN ('weight', 'height')"),
    )


def downgrade():
    op.drop_index(
        "uq_day_measurement",
        table_name="entries",
        postgresql_where=sa.text("kind IN ('weight', 'height')"),
        sqlite_where=sa.text("kind IN ('weight', 'height')"),
    )
    op.drop_index(op.f("ix_entries_owner"), table_name="entries")
    op.drop_index(op.f("ix_entries_day"), table_name="entries")
    op.drop_table("entries")
    op.drop_index(op.f("ix_diary_days_owner"), table_name="diary_days")
    op.drop_index("ix_days_owner_label", table_name="diary_days")
    op.drop_table("diary_days")
    op.drop_index(op.f("ix_time_settings_owner"), table_name="time_settings")
    op.drop_table("time_settings")
    op.drop_index(op.f("ix_target_versions_owner"), table_name="target_versions")
    op.drop_table("target_versions")
    op.drop_index(op.f("ix_saved_meals_owner"), table_name="saved_meals")
    op.drop_table("saved_meals")
    op.drop_index("ix_records_retention", table_name="records")
    op.drop_index(op.f("ix_records_owner"), table_name="records")
    op.drop_table("records")
    op.drop_index(op.f("ix_jobs_owner"), table_name="jobs")
    op.drop_index("ix_jobs_due", table_name="jobs")
    op.drop_table("jobs")
    op.drop_index(op.f("ix_drafts_owner"), table_name="drafts")
    op.drop_table("drafts")
    op.drop_table("deletion_ledger")
    op.drop_table("accounts")
