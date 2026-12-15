from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.beta import prepare_model_call
from nutrium.config import Settings
from nutrium.storage import Draft, Entry, Job, ModelCost
from nutrium.telegram_identity import TelegramDiary


def test_concurrent_miniapp_bootstrap_and_confirmation(factory):
    if factory.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL transaction advisory locks")
    from test_miniapp_stage2 import FOOD as MINI_FOOD
    from test_miniapp_stage2 import OWNER as CHAT
    from test_miniapp_stage2 import SETTINGS, Client, signed

    from nutrium.miniapp import call
    from nutrium.storage import Account, TelegramSession

    barrier = Barrier(2)
    raw = signed(CHAT)

    def bootstrap(_):
        barrier.wait(timeout=10)
        return call(factory, SETTINGS, {"action": "bootstrap", "data": {}}, raw)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(bootstrap, range(2)))
    assert all(code == 200 for code, _ in results)
    assert results[0][1]["generation"] == results[1][1]["generation"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 1
        assert db.scalar(select(func.count()).select_from(TelegramSession)) == 1

    client = Client(factory, CHAT)
    client.enroll()
    draft = client.send("new_food", {"items": [MINI_FOOD]})
    data = {k: draft[k] for k in ("id", "version", "items")}

    def confirm(_):
        barrier.wait(timeout=10)
        return call(
            factory,
            SETTINGS,
            {
                "action": "confirm_food",
                "data": data,
                "generation": client.generation,
                "operation": uuid4().hex,
            },
            raw,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(confirm, range(2)))
    assert any(code == 200 for code, _ in results)
    assert all(code in (200, 400) for code, _ in results)
    assert len([e for e in client.send("diary")["entries"] if e["kind"] == "food"]) == 1


def test_provider_budget_persists_across_clock_change(factory):
    settings = Settings(
        pilot=True,
        allowlist=str(OWNER),
        polza_key="placeholder",
        provider_calls_per_account=1,
        provider_calls_global=1,
    )
    enroll(factory, settings)
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, OWNER, NOW)
        task = app.job("mini_food", "first", {})
        task.attempts = 1
        assert prepare_model_call(app, task, "mini_food")
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, OWNER, NOW + timedelta(minutes=2))
        app.set_clock("Pacific/Auckland", 0)
        task = app.job("mini_food", "second", {})
        task.attempts = 1
        assert not prepare_model_call(app, task, "voice")
        row = db.scalar(select(ModelCost))
        assert row.data["cost_rub"] is None


def test_concurrent_provider_calls_share_a_global_slot_until_rolling_expiry(factory):
    if factory.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL transaction advisory locks")
    config = Settings(
        pilot=True,
        allowlist=f"{OWNER},{OWNER + 1}",
        polza_key="fixture",
        provider_calls_per_account=1,
        provider_calls_global=1,
    )
    with factory.begin() as db:
        owners = [
            TelegramDiary.for_chat(db, config, chat, NOW, create=True).owner
            for chat in (OWNER, OWNER + 1)
        ]
    barrier = Barrier(2)

    def reserve(owner):
        with factory.begin() as db:
            app = TelegramDiary.open(db, config, owner, NOW)
            job = app.job("mini_food", "simultaneous", {})
            job.attempts = 1
            barrier.wait(timeout=5)
            return prepare_model_call(app, job, "mini_food")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, owners))
    assert sorted(results) == [False, True]
    winner = owners[results.index(True)]
    cutoff = NOW + timedelta(hours=24)
    for at, allowed in ((cutoff - timedelta(seconds=1), False), (cutoff, True)):
        with factory.begin() as db:
            app = TelegramDiary.open(db, config, winner, at)
            job = app.job("mini_food", at.isoformat(), {})
            job.attempts = 1
            assert prepare_model_call(app, job, "mini_food") is allowed


def test_frequent_meal_identity_and_template_snapshots(factory):
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        for food in (FOOD, FOOD.change(amount=350), FOOD.correct({"kcal": 96})):
            draft = app.new_food([food])
            app.confirm(draft.id, draft.version)
        assert app.same_meal(FOOD.snapshot(), FOOD.change(amount=350).snapshot())
        assert not app.same_meal(FOOD.snapshot(), FOOD.correct({"kcal": 96}).snapshot())
        assert not list(app.db.scalars(app.records("meal_offer")))
        app.apply_meal({"name": "Яблоки на завтрак", "items": [FOOD.snapshot(), FOOD.snapshot()]})
        saved = app.export_data()["saved_meals"][0]
        assert saved["name"] == "Яблоки на завтрак"
        assert len(saved["ingredients"]) == 2
        assert saved["actual"]["kcal"] == 104
        assert (
            app.db.scalar(select(func.count()).select_from(Draft).where(Draft.state == "confirmed"))
            == 3
        )


def test_move_weight_requires_stable_destination_confirmation(factory):
    from nutrium.domain import RuleError

    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        source = app.resolve_day("yesterday")
        today = app.day_at(NOW)
        old = app.measure(source, "weight", 74.2)
        current = app.measure(today, "weight", 75.2)
        db.flush()
        stale = app.new_move(old.id, today.id)
        assert stale.data["replacement"]["value"] == 75.2
        app.measure(today, "weight", 75.3, expected=current.version)
        with pytest.raises(RuleError, match="изменилось"), db.begin_nested():
            app.confirm(stale.id, stale.version)
        latest = app.new_move(old.id, today.id)
        app.confirm(latest.id, latest.version)
        assert not [row for row in app.entries(source) if row.kind == "weight"]
        assert [row.data["value"] for row in app.entries(today) if row.kind == "weight"] == [74.2]


def test_restored_jobs_are_quarantined_but_history_survives(factory):
    from nutrium.ops import quarantine_pending
    from nutrium.storage import Record

    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        draft = app.new_food([FOOD])
        app.confirm(draft.id, draft.version)
        report = app.record("report", "old-period", {"delivery": "queued", "delivered": False})
        job = app.job("report", "pending", {"id": report.id})
        incomplete_job = app.job("report", "incomplete-payload", {})
        invalid_job = app.job("report", "invalid-payload", {"id": []})
        feedback = app.record("feedback", "note", {"text": "Synthetic feedback"})
        wrong_record_job = app.job("report", "wrong-record", {"id": feedback.id})
        quota = app.reserve_food("reserved")
        generation = app.account.generation
    recovered = NOW + timedelta(days=1)
    quarantine_pending(factory, recovered)
    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, recovered)
        assert app.account.generation != generation
        assert app.identity.message_id is None
        assert db.get(Job, job.id).status == "uncertain"
        assert db.get(Record, report.id).data["delivery"] == "uncertain"
        assert db.get(Job, incomplete_job.id).status == "uncertain"
        assert db.get(Job, invalid_job.id).status == "uncertain"
        assert db.get(Job, wrong_record_job.id).status == "uncertain"
        assert db.get(Record, feedback.id).data == {"text": "Synthetic feedback"}
        assert db.get(Record, quota.id).data["state"] == "released"
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.kind == "food")) == 1
