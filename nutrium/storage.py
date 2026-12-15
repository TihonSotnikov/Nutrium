"""SQLAlchemy persistence and transactional workflow records."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.types import TypeDecorator

Json = JSON().with_variant(JSONB(), "postgresql")


class Instant(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    generation: Mapped[str] = mapped_column(String(32))
    created: Mapped[datetime] = mapped_column(Instant)
    trial_until: Mapped[datetime | None] = mapped_column(Instant)
    paid_until: Mapped[datetime | None] = mapped_column(Instant)
    profile: Mapped[dict] = mapped_column(Json, default=dict)
    profile_version: Mapped[int] = mapped_column(default=0)
    settings: Mapped[dict] = mapped_column(Json, default=dict)
    active_target: Mapped[str | None] = mapped_column(String(32))
    observation: Mapped[dict] = mapped_column(Json, default=dict)
    questionnaire: Mapped[dict | None] = mapped_column(Json, nullable=True)


class TelegramSession(Base):
    __tablename__ = "telegram_sessions"
    owner: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("accounts.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    chat: Mapped[int] = mapped_column(BigInteger, unique=True)
    # Keep retired presentation columns for existing databases and compatible rollback.
    screen: Mapped[dict] = mapped_column(Json, default=dict)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    revision: Mapped[int] = mapped_column(default=0)


class Owned:
    owner: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )


class TimeSetting(Owned, Base):
    __tablename__ = "time_settings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    effective: Mapped[datetime] = mapped_column(Instant)
    zone: Mapped[str] = mapped_column(String(80))
    minute: Mapped[int]
    __table_args__ = (UniqueConstraint("owner", "effective"),)


class Day(Owned, Base):
    __tablename__ = "diary_days"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    start: Mapped[datetime] = mapped_column(Instant)
    label: Mapped[str] = mapped_column(String(10))
    config: Mapped[str] = mapped_column(ForeignKey("time_settings.id", ondelete="CASCADE"))
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    historical_target: Mapped[dict | None] = mapped_column(Json, nullable=True)
    status: Mapped[str | None] = mapped_column(String(12))
    prompt: Mapped[dict] = mapped_column(Json, default=dict)
    __table_args__ = (
        UniqueConstraint("owner", "start"),
        Index("ix_days_owner_label", "owner", "label"),
    )


class TargetVersion(Owned, Base):
    __tablename__ = "target_versions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    effective: Mapped[datetime] = mapped_column(Instant)
    kcal: Mapped[int]
    protein: Mapped[int]
    fat: Mapped[int]
    carbs: Mapped[int]
    details: Mapped[dict] = mapped_column(Json)
    __table_args__ = (
        CheckConstraint(
            "abs(kcal - (4 * protein + 9 * fat + 4 * carbs)) <= 15 AND kcal > 0 "
            "AND protein >= 0 AND fat >= 0 AND carbs >= 0",
            name="consistent_target_energy",
        ),
    )


class Entry(Owned, Base):
    __tablename__ = "entries"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    day: Mapped[str] = mapped_column(ForeignKey("diary_days.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(default=1)
    confirmed: Mapped[datetime] = mapped_column(Instant)
    config: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(Json)
    __table_args__ = (
        Index(
            "uq_day_measurement",
            "owner",
            "day",
            "kind",
            unique=True,
            postgresql_where=kind.in_(("weight", "height")),
            sqlite_where=kind.in_(("weight", "height")),
        ),
    )


class Draft(Owned, Base):
    __tablename__ = "drafts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    updated: Mapped[datetime] = mapped_column(Instant)
    version: Mapped[int] = mapped_column(default=1)
    data: Mapped[dict] = mapped_column(Json)
    state: Mapped[str] = mapped_column(String(12), default="open")


class SavedMeal(Owned, Base):
    __tablename__ = "saved_meals"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    data: Mapped[dict] = mapped_column(Json)
    version: Mapped[int] = mapped_column(default=1)
    uses: Mapped[int] = mapped_column(default=0)


class Record(Owned, Base):
    """Versioned workflow payloads whose kind and key determine idempotency."""

    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    key: Mapped[str] = mapped_column(String(180))
    created: Mapped[datetime] = mapped_column(Instant)
    data: Mapped[dict] = mapped_column(Json)
    __table_args__ = (
        UniqueConstraint("owner", "kind", "key"),
        Index("ix_records_retention", "kind", "created"),
    )


class Job(Owned, Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    generation: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(180))
    due: Mapped[datetime] = mapped_column(Instant)
    created: Mapped[datetime] = mapped_column(Instant, default=lambda: datetime.now(UTC))
    status: Mapped[str] = mapped_column(String(16), default="ready")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(Json)
    __table_args__ = (
        UniqueConstraint("owner", "generation", "kind", "key"),
        Index("ix_jobs_due", "status", "due"),
    )


class Deletion(Base):
    __tablename__ = "deletion_ledger"
    account_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    cutoff: Mapped[datetime] = mapped_column(Instant, primary_key=True)
    operation: Mapped[str] = mapped_column(String(12), primary_key=True)


def sessions(url: str):
    options = {}
    if make_url(url).get_backend_name() == "postgresql":
        options = {"connect_args": {"connect_timeout": 5}, "pool_timeout": 10}
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True, **options)
    if engine.dialect.name == "sqlite":
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return sessionmaker(engine, expire_on_commit=False)


class ModelCost(Base):
    __tablename__ = "model_costs"
    owner: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    task: Mapped[str] = mapped_column(String(32), primary_key=True)
    attempt: Mapped[int] = mapped_column(primary_key=True)
    created: Mapped[datetime] = mapped_column(Instant)
    data: Mapped[dict] = mapped_column(Json)


class PilotLimit(Base):
    __tablename__ = "pilot_limits"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("value >= 0", name="nonnegative_pilot_limit"),)


class ProviderBalanceRecord(Base):
    """Shared wallet state and operation receipts, independent of administrator accounts."""

    __tablename__ = "provider_balance_records"
    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    created: Mapped[datetime] = mapped_column(Instant)
    data: Mapped[dict] = mapped_column(Json)


class PilotTester(Base):
    """Operator admission grant, not an application account or an administrator role."""

    __tablename__ = "pilot_testers"
    chat: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    __table_args__ = (
        CheckConstraint("chat > 0 AND chat < 4503599627370496", name="valid_tester_chat"),
    )


def effective_limit(db, settings, name):
    if settings.pilot and settings.beta_tools:
        override = db.get(PilotLimit, name)
        if override is not None:
            return override.value
    return getattr(settings, name)
