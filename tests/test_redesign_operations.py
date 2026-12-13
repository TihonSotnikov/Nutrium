from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendRichMessage
from sqlalchemy import func, select
from test_workflows import FOOD, NOW, OWNER, PILOT, PROFILE, enroll

from nutrium.beta import prepare_model_call
from nutrium.config import Settings
from nutrium.controller import handle_event
from nutrium.presentation import TelegramDiary
from nutrium.storage import Account, Draft, Entry, Job, ModelCost, TelegramSession
from nutrium.worker import claim, send_screen


def test_parallel_first_updates_and_confirmation(factory):
    if factory.kw["bind"].dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL transaction advisory locks")

    def parallel(run):
        barrier = Barrier(2)

        def one(index):
            barrier.wait(timeout=5)
            return run(index)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(one, range(2)))

    def start(_):
        return handle_event(factory, PILOT, OWNER, "same-update", NOW, raw="/start")

    assert parallel(start) == ["ok", "ok"]
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.owner != OWNER
        assert db.scalar(select(func.count()).select_from(Account)) == 1
        assert db.scalar(select(func.count()).select_from(TelegramSession)) == 1
        revision = app.presentation.revision
        assert revision == 1
        app.confirm_profile(PROFILE, app.target_plan(PROFILE)[0])
        draft = app.new_food([FOOD])
        app.show("draft", id=draft.id)
        app.presentation.message_id = 42
        button = f"{app.presentation.revision}~ok:{draft.version}"

    def confirm(index):
        return handle_event(
            factory,
            PILOT,
            OWNER,
            f"tap-{index}",
            NOW,
            callback_data=button,
            message_id=42,
        )

    assert sorted(parallel(confirm)) == ["ok", "stale"]
    with factory() as db:
        food_count = select(func.count()).select_from(Entry).where(Entry.kind == "food")
        assert db.scalar(food_count) == 1
        receipts = select(func.count()).select_from(Job).where(Job.key.like("receipt:%"))
        assert db.scalar(receipts) == 1


def test_network_wait_does_not_block_navigation(factory, monkeypatch):
    import asyncio

    asyncio.run(navigate_while_sending(factory, monkeypatch))


async def navigate_while_sending(factory, monkeypatch):
    import asyncio

    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    sending = asyncio.Event()
    resume = asyncio.Event()
    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.kind == "screen"))

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def send_rich_message(self, **kwargs):
            sending.set()
            await resume.wait()
            return SimpleNamespace(message_id=101)

    assert claim(factory, PILOT, key, OWNER) == "screen"
    operation = asyncio.create_task(send_screen(factory, PILOT, Bot(), OWNER, key))
    await asyncio.wait_for(sending.wait(), timeout=2)
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(
                handle_event, factory, PILOT, OWNER, "start-while-sending", NOW, raw="/start"
            ),
            timeout=2,
        )
        assert result == "ok"
    finally:
        resume.set()
        await operation

    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        assert app.presentation.message_id == 100
        assert db.scalar(select(Job.id).where(Job.kind == "screen_cleanup", Job.key == "101"))
        assert app.presentation.revision == 2
        assert db.get(Job, key).status == "done"


@pytest.mark.parametrize("acknowledged", [True, False])
def test_receipt_cleanup_requires_acknowledgement(factory, monkeypatch, acknowledged):
    import asyncio

    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        draft = app.new_food([FOOD])
        app.edit_draft(draft, source_ids=[15, 16])
        app.show("draft", id=draft.id)
        click = f"{app.presentation.revision}~ok:{draft.version}"
    assert (
        handle_event(factory, PILOT, OWNER, "confirm", NOW, callback_data=click, message_id=100)
        == "ok"
    )

    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.key.like("receipt:%")))
        assert not db.scalar(select(Job).where(Job.kind == "screen_cleanup"))

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def send_rich_message(self, **kwargs):
            assert "Яблоко" in kwargs["rich_message"].html
            assert kwargs["reply_markup"] is None
            if not acknowledged:
                raise TelegramNetworkError(SendRichMessage(**kwargs), "unknown")
            return SimpleNamespace(message_id=101)

    assert claim(factory, PILOT, key, OWNER) == "screen"
    asyncio.run(send_screen(factory, PILOT, Bot(), OWNER, key))
    assert claim(factory, PILOT, key, OWNER) is None
    with factory() as db:
        cleanup = db.scalars(select(Job.key).where(Job.kind == "screen_cleanup")).all()
        assert sorted(cleanup) == (["15", "16"] if acknowledged else [])
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.kind == "food")) == 1


def test_beta_access_revoked_callbacks_and_multi_photo_feedback(factory):
    enroll(factory)
    assert handle_event(factory, PILOT, OWNER + 1, "admin", NOW, raw="/admin") == "unknown"
    assert handle_event(factory, PILOT, OWNER, "admin", NOW, raw="/admin") == "ok"
    assert handle_event(factory, PILOT, OWNER, "feedback-start", NOW, raw="/feedback") == "ok"
    assert (
        handle_event(
            factory,
            PILOT,
            OWNER,
            "album",
            NOW,
            raw="Кнопка",
            photo=["photo-one", "photo-two"],
        )
        == "ok"
    )
    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        button = f"{app.presentation.revision}~feedback_send"
    disabled = Settings(pilot=True, allowlist=str(OWNER), beta_tools=False)
    assert (
        handle_event(
            factory,
            disabled,
            OWNER,
            "forged",
            NOW,
            callback_data=button,
            message_id=100,
        )
    ) == "error"
    assert handle_event(factory, PILOT, OWNER, "resume", NOW, raw="/feedback") == "ok"
    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        button = f"{app.presentation.revision}~feedback_send"
    assert (
        handle_event(factory, PILOT, OWNER, "submit", NOW, callback_data=button, message_id=100)
        == "ok"
    )
    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        row = db.scalar(app.records("feedback"))
        assert row.data["photos"] == ["photo-one", "photo-two"]
        assert row.data["context"]["screen"] == "admin"
        assert "card" not in row.data


def test_pilot_feedback_includes_sanitized_provider_status_without_showing_usage(factory):
    from nutrium.screens import render

    other = 999_123_456
    config = Settings(
        pilot=True, allowlist=f"{OWNER},{other}", admin_ids=str(OWNER), polza_key="fixture"
    )
    enroll(factory, config)
    with factory.begin() as db:
        participant = TelegramDiary.for_chat(db, config, other, NOW, create=True)
        app = TelegramDiary.open(db, config, OWNER, NOW)
        own = app.job("profile", "own-attempt", {})
        unrelated = participant.job("profile", "other-attempt", {})
        assert prepare_model_call(app, own, "profile")
        assert prepare_model_call(participant, unrelated, "profile")
        for attempt in db.scalars(select(ModelCost)):
            attempt.data = {**attempt.data, "raw_fixture": "never copied", "cost_rub": 0.2}
        own_id, unrelated_id = own.id, unrelated.id
    assert handle_event(factory, config, OWNER, "admin-feedback", NOW, raw="/admin") == "ok"
    with factory.begin() as db:
        app = TelegramDiary.open(db, config, OWNER, NOW)
        screen = render(app, app.presentation.screen)
        assert ("Отзывы участников", "owner") in screen.buttons[0]
        assert "Учтённые расходы · 0,4000 ₽" in screen.plain_text()
    assert handle_event(factory, config, OWNER, "start-feedback", NOW, raw="/feedback") == "ok"
    with factory() as db:
        app = TelegramDiary.open(db, config, OWNER, NOW)
        context = app.presentation.screen["context"]
        (provider,) = [row for row in context["actions"] if row["type"] == "provider"]
        assert provider["operation"] == own_id
        assert provider["result"] == "started" and provider["category"] == "profile"
        assert unrelated_id not in str(context)
        assert "cost_rub" not in provider and "raw_fixture" not in provider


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
        task = app.job("recognize", "first", {})
        task.attempts = 1
        assert prepare_model_call(app, task, "food")
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, OWNER, NOW + timedelta(minutes=2))
        app.set_clock("Pacific/Auckland", 0)
        task = app.job("recognize", "second", {})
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
            job = app.job("profile", "simultaneous", {})
            job.attempts = 1
            barrier.wait(timeout=5)
            return prepare_model_call(app, job, "profile")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, owners))
    assert sorted(results) == [False, True]
    winner = owners[results.index(True)]
    cutoff = NOW + timedelta(hours=24)
    for at, allowed in ((cutoff - timedelta(seconds=1), False), (cutoff, True)):
        with factory.begin() as db:
            app = TelegramDiary.open(db, config, winner, at)
            job = app.job("profile", at.isoformat(), {})
            job.attempts = 1
            assert prepare_model_call(app, job, "profile") is allowed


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
        quota = app.reserve_food("reserved")
        generation = app.account.generation
    recovered = NOW + timedelta(days=1)
    quarantine_pending(factory, recovered)
    with factory() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, recovered)
        assert app.account.generation != generation
        assert app.presentation.message_id is None
        assert db.get(Job, job.id).status == "uncertain"
        assert db.get(Record, report.id).data["delivery"] == "uncertain"
        assert db.get(Record, quota.id).data["state"] == "released"
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.kind == "food")) == 1


def test_beta_export_packages_media_without_file_ids(factory, monkeypatch):
    import asyncio
    import base64
    import json
    from io import BytesIO
    from zipfile import ZipFile

    from PIL import Image

    from nutrium.worker import send_export

    image = BytesIO()
    Image.new("RGB", (240, 180), color=(90, 90, 90)).save(image, format="JPEG")
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        feedback = app.record(
            "feedback",
            "example",
            {
                "audience": "beta",
                "text": "Пример",
                "context": {"screen": "today"},
                "photos": ["first-file-id", "second-file-id"],
                "miniapp_images": [base64.b64encode(image.getvalue()).decode()],
            },
        )
        job = app.job("feedback_export", "share", {"ids": [feedback.id]})
        db.flush()
        key = job.id
    assert claim(factory, PILOT, key, OWNER) == "feedback_export"

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def download(self, file_id, *, destination, timeout):
            Image.new("RGB", (240, 180), color=(90, 90, 90)).save(destination, format="JPEG")

        async def send_document(self, chat, attachment, *, caption):
            assert chat == OWNER and attachment.filename == "nutrium-feedback.zip"
            with ZipFile(BytesIO(attachment.data)) as zipped:
                raw = zipped.read("feedback.json")
                assert b"file-id" not in raw
                item = json.loads(raw)[0]
                assert item["context"] == {"screen": "today"}
                assert len(item["media"]) == 3
                assert all(zipped.read(path).startswith(b"\xff\xd8") for path in item["media"])

    asyncio.run(send_export(factory, PILOT, Bot(), OWNER, key))
    with factory() as db:
        assert db.get(Job, key).status == "done"
