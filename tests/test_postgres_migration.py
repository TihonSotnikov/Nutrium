import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from nutrium.storage import (
    Account,
    Job,
    ModelCost,
    PilotTester,
    ProviderBalanceRecord,
    Record,
    TargetVersion,
    TelegramSession,
    sessions,
)


def test_upgrade_populated_0002(monkeypatch):
    url = os.getenv("NUTRIUM_TEST_POSTGRES")
    if not url:
        pytest.skip("Requires PostgreSQL and Alembic")
    monkeypatch.setenv("SYNTHETIC", "false")
    monkeypatch.setenv("PILOT", "true")
    monkeypatch.setenv("ADMIN_IDS", "12")
    old_ids = {12, 13, 14, 15, 16, 17, 18, 19, 20, 21}
    monkeypatch.setenv("ALLOWLIST", ",".join(map(str, sorted(old_ids))))
    schema = "migration_" + uuid4().hex
    administrative = sessions(url).kw["bind"]
    with administrative.begin() as connection:
        connection.execute(CreateSchema(schema))
    migration_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    monkeypatch.setenv("DATABASE_URL", migration_url.render_as_string(hide_password=False))
    factory = sessions(migration_url)
    try:
        command.upgrade(Config("alembic.ini"), "0002")
        with factory.kw["bind"].begin() as connection:
            connection.exec_driver_sql(
                """
                INSERT INTO accounts
                  (id, generation, created, profile, profile_version, settings,
                   observation, screen, message_id, revision)
                VALUES
                  (12, 'legacy', now(), '{"height": 177}', 1, '{}', '{}',
                   '{"name": "today"}', 123, 8)
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO target_versions (id, effective, kcal, protein, fat, carbs, details, owner)
                VALUES ('legacy-target', now(), 2000, 88, 56, 286, '{}', 12)
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO jobs (id, generation, kind, key, due, status, attempts, data, owner)
                VALUES ('legacy-job', 'legacy', 'screen', '8', now(), 'ready', 0, '{}', 12)
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO model_costs (task, attempt, created, data)
                VALUES ('legacy-job', 1, now(), '{"result": "ok", "category": "food"}')
                """
            )
        command.upgrade(Config("alembic.ini"), "0004")
        instant = datetime(2026, 1, 1, tzinfo=UTC)
        wallet = {
            "confirmed_pnp": 12,
            "topups_pnp": 3,
            "counter": {"usage": 2, "reset": None, "period": "lifetime", "key": "fixture"},
            "last_usage": 2.5,
        }
        receipt = {"action": "admin_nodul_topup", "amount": 3}
        operation = uuid4().hex
        with factory.begin() as db:
            db.add(Account(id=13, generation="other", created=instant))
            db.flush()
            for owner, kind, key, created, data in (
                (12, "admin_balance", "polza", instant, {"amount": 100}),
                (13, "admin_balance", "polza", instant + timedelta(seconds=1), {"amount": 200}),
                (12, "admin_nodul_balance", "wallet", instant, {"confirmed_pnp": 10}),
                (13, "admin_nodul_balance", "wallet", instant + timedelta(seconds=1), wallet),
                (13, "admin_nodul_op", operation, instant, receipt),
            ):
                db.add(
                    Record(
                        owner=owner, id=uuid4().hex, kind=kind, key=key, created=created, data=data
                    )
                )
        collision = uuid4().hex
        with factory.begin() as db:
            db.add(
                Record(
                    owner=12,
                    id=collision,
                    kind="admin_nodul_op",
                    key=operation,
                    created=instant,
                    data={**receipt, "amount": 4},
                )
            )
        with pytest.raises(RuntimeError, match="Conflicting historical provider operation"):
            command.upgrade(Config("alembic.ini"), "head")
        with factory.begin() as db:
            assert "provider_balance_records" not in inspect(db.connection()).get_table_names()
            assert len(db.scalars(select(Record)).all()) == 6
            db.delete(db.get(Record, collision))
        command.upgrade(Config("alembic.ini"), "0005")
        monkeypatch.setenv("ADMIN_IDS", " ")
        with pytest.raises(RuntimeError, match="ADMIN_IDS"):
            command.upgrade(Config("alembic.ini"), "head")
        monkeypatch.setenv("ADMIN_IDS", "12")
        monkeypatch.setenv("ALLOWLIST", " ")
        with pytest.raises(RuntimeError, match="complete effective ALLOWLIST"):
            command.upgrade(Config("alembic.ini"), "head")
        monkeypatch.setenv("ALLOWLIST", ",".join(map(str, sorted(old_ids))))
        command.upgrade(Config("alembic.ini"), "head")
        with factory.begin() as db:
            assert db.get(Account, 12).profile == {"height": 177}
            assert set(db.scalars(select(PilotTester.chat))) == old_ids
            state = db.scalar(select(TelegramSession).where(TelegramSession.chat == 12))
            assert (state.owner, state.message_id, state.revision) == (12, 123, 8)
            assert state.screen == {"name": "today"}
            assert db.get(Job, "legacy-job").created == db.get(Job, "legacy-job").due
            assert db.get(ModelCost, ("legacy-job", 1)).owner is None
            balance = db.get(ProviderBalanceRecord, ("admin_balance", "polza"))
            assert balance.data == {"amount": 200}
            assert balance.created == instant + timedelta(seconds=1)
            assert db.get(ProviderBalanceRecord, ("admin_nodul_balance", "wallet")).data == wallet
            assert db.get(ProviderBalanceRecord, ("admin_nodul_op", operation)).data == receipt
            assert len(db.scalars(select(Record)).all()) == 5
            db.delete(db.get(Account, 13))
            legacy = db.get(TargetVersion, "legacy-target")
            assert legacy.kcal == 2000
            db.add(
                TargetVersion(
                    owner=12,
                    id="rounded",
                    effective=legacy.effective,
                    kcal=2000,
                    protein=90,
                    fat=55,
                    carbs=285,
                    details={},
                )
            )
        with factory() as db:
            assert db.get(TargetVersion, "rounded").kcal == 2000
            assert set(db.scalars(select(PilotTester.chat))) == old_ids
            assert db.get(ProviderBalanceRecord, ("admin_balance", "polza")).data == {"amount": 200}
            assert db.get(ProviderBalanceRecord, ("admin_nodul_balance", "wallet")).data == wallet
            assert db.get(ProviderBalanceRecord, ("admin_nodul_op", operation)).data == receipt
            columns = {
                column["name"] for column in inspect(db.connection()).get_columns("accounts")
            }
            assert not columns & {"message_id", "screen", "revision"}
    finally:
        factory.kw["bind"].dispose()
        with administrative.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        administrative.dispose()


def test_fresh_install_reaches_head(monkeypatch):
    url = os.getenv("NUTRIUM_TEST_POSTGRES")
    if not url:
        pytest.skip("Requires PostgreSQL and Alembic")
    monkeypatch.setenv("SYNTHETIC", "true")
    monkeypatch.setenv("ALLOWLIST", " ")
    monkeypatch.setenv("ADMIN_IDS", " ")
    schema = "fresh_" + uuid4().hex
    administrative = sessions(url).kw["bind"]
    with administrative.begin() as connection:
        connection.execute(CreateSchema(schema))
    migration_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    monkeypatch.setenv("DATABASE_URL", migration_url.render_as_string(hide_password=False))
    factory = sessions(migration_url)
    try:
        command.upgrade(Config("alembic.ini"), "0006")
        with factory.begin() as db:
            from nutrium.application import Diary
            from nutrium.config import Settings

            app = Diary.create(db, Settings(_env_file=None), datetime.now(UTC))
            assert app.access() == "onboarding"
            owner = app.owner
            day = app.day_at(app.now)
            day_id = day.id
            assert day.owner == owner
            old = app.record("report", "automatic:old", {"period": 7})
            new = app.record("report", "manual:new", {"period": 7, "format": 2})
            survey = app.record("mini_survey", "completed", {"kept": True})
            receipt = app.record("mini_receipt", "old-report", {"action": "report", "result": {}})
            ids = old.id, new.id, survey.id, receipt.id
            assert set(inspect(db.connection()).get_table_names()) >= {
                "accounts",
                "telegram_sessions",
                "jobs",
                "model_costs",
                "provider_balance_records",
                "pilot_testers",
                "drafts",
            }
        command.upgrade(Config("alembic.ini"), "head")
        with factory() as db:
            from nutrium.storage import Day

            old, new, survey, receipt = (db.get(Record, key) for key in ids)
            assert old is None and receipt is None
            assert new.data["format"] == 2 and survey.data == {"kept": True}
            assert db.get(Day, day_id).owner == owner
            assert db.get(Account, owner) is not None
    finally:
        factory.kw["bind"].dispose()
        with administrative.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        administrative.dispose()
