"""The Mini App safely takes over existing accounts and pending delivery jobs."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium import worker
from nutrium.storage import Entry, Job, Record
from nutrium.telegram_identity import TelegramDiary


def test_retired_chat_jobs_do_not_execute(factory, monkeypatch):
    settings = PILOT.model_copy(update={"miniapp_url": "https://example.test"})
    enroll(factory, settings)
    monkeypatch.setattr(worker, "now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        app.identity.screen = {"name": "food_reply"}
        app.identity.message_id = 123
        app.identity.revision = 42
        draft = app.new_food([FOOD])
        entry = app.confirm(draft.id, draft.version)["ids"][0]
        app.reserve_food("old-recognition")
        kinds = (
            "recognize",
            "profile",
            "voice",
            "screen",
            "screen_cleanup",
            "completeness",
            "data_export",
            "feedback_export",
        )
        jobs = [app.job(kind, kind, {"reservation": "old-recognition"}) for kind in kinds]
        db.flush()
        keys, owner = [job.id for job in jobs], app.owner
    # No actual bot or provider is available. The retired jobs must never reach either.
    for key in keys:
        asyncio.run(worker.run_job(factory, settings, object(), key, owner))
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        assert app.owner == owner
        assert app.identity.message_id == 123 and app.identity.revision == 42
        assert db.get(Entry, entry) is not None
        assert app.record("quota", "old-recognition").data["state"] == "released"
        assert all(
            db.get(Job, key).status == "canceled" and not db.get(Job, key).data for key in keys
        )


def test_queued_weight_notice_and_uncertain_report_survive_upgrade(factory, monkeypatch):
    settings = PILOT.model_copy(update={"miniapp_url": "https://example.test"})
    enroll(factory, settings)
    monkeypatch.setattr(worker, "now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        app.apply_settings({"schedule": ["weight", {"enabled": True, "hour": 15, "minute": 0}]})
        reminder = {
            "kind": "weight",
            "day": app.day_at(NOW).id,
            "clock": app.config_at(NOW).id,
            "scheduled": NOW.isoformat(),
        }
        # This is the actual payload emitted by the preceding implementation.
        old = app.job(
            "screen", "old-weight", {"background": {"name": "today", "reminder": reminder}}
        )
        report = app.record("report", "old-report", {"delivery": "pending", "delivered": False})
        uncertain = app.job(
            "report", "old-report", {"id": report.id}, due=NOW - timedelta(seconds=1)
        )
        uncertain.status = "sending"
        db.flush()
        owner, old_id, uncertain_id = app.owner, old.id, uncertain.id

    sent = []

    class Bot:
        async def send_message(self, chat, text, reply_markup):
            sent.append((chat, text, reply_markup.inline_keyboard[0][0].web_app.url))
            return SimpleNamespace(message_id=321)

    for _ in range(2):
        for key in (old_id, uncertain_id):
            asyncio.run(worker.run_job(factory, settings, Bot(), key, owner))
    assert len(sent) == 1 and sent[0][0] == OWNER
    assert sent[0][2].endswith("destination=weight")
    with factory() as db:
        assert db.get(Job, old_id).status == "done"
        assert db.get(Job, uncertain_id).status == "uncertain"
        report = db.scalar(
            select(Record).where(Record.kind == "report", Record.key == "old-report")
        )
        assert report.data["delivery"] == "uncertain" and not report.data["delivered"]
