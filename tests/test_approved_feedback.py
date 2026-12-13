import asyncio
from datetime import timedelta

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage, SendRichMessage
from sqlalchemy import select
from test_pilot_functional import Chat
from test_testing_feedback import actions, click, send
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.controller import handle_event
from nutrium.domain import RuleError
from nutrium.presentation import TelegramDiary
from nutrium.screens import render
from nutrium.storage import Draft, Entry, Job, SavedMeal
from nutrium.telegram import keyboard, rich
from nutrium.worker import run_job


def deliver_jobs(factory, chat, *, foreground=False, background=None):
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        if foreground:
            jobs = [app.screen_job().id]
        else:
            jobs = list(
                db.scalars(
                    select(Job.id).where(Job.data["background"]["name"].as_string() == background)
                )
            )
        owner = app.owner
    for job in jobs:
        asyncio.run(run_job(factory, PILOT, chat, job, owner))


def notification_tap(factory, data, message_id, key):
    return handle_event(
        factory,
        PILOT,
        OWNER,
        key,
        NOW,
        callback_data=data,
        message_id=message_id,
        bot_message=True,
    )


def test_feedback_resume_callback_is_compact_and_cannot_poison_home(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        draft = app.new_food([FOOD])
        app.show("draft", id=draft.id, back={"name": "today"})
        app.record(
            "notification",
            "n" * 32,
            {
                "generation": app.account.generation,
                "state": {"name": "feedback_ack"},
                "buttons": [[("Вернуться к черновику", f"draft:{draft.id}")]],
            },
        )

    assert click(factory, "feedback", "feedback") == "ok"
    assert send(factory, "feedback-text", "Экран не открывается") == "ok"
    assert click(factory, "feedback-send", "feedback_send") == "ok"
    chat = Chat()
    deliver_jobs(factory, chat, background="feedback_ack")
    deliver_jobs(factory, chat, foreground=True)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.show("settings", fresh=True)
    deliver_jobs(factory, chat, foreground=True)
    notification = next(
        button.callback_data
        for _, markup in chat.messages.values()
        if markup
        for row in markup.inline_keyboard
        for button in row
        if "~notify:" in button.callback_data
    )
    assert notification.endswith(":0") and len(notification.encode()) <= 64
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        active_message = app.presentation.message_id
    assert notification_tap(factory, notification, active_message, "resume-live-draft") == "ok"
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.cancel(app.owned(Draft, draft.id))
    assert send(factory, "exit", "/start") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    assert click(factory, "another-feedback", "feedback") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "feedback"
        assert not app.entries(app.day_at(NOW))


def test_recovery_is_a_distinct_delivery_with_working_food_and_feedback(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)

    class RejectHome(Chat):
        async def send_rich_message(self, *, chat_id, rich_message, reply_markup, **kwargs):
            raise TelegramBadRequest(
                SendRichMessage(chat_id=chat_id, rich_message=rich_message), "BUTTON_DATA_INVALID"
            )

        async def send_message(self, *, text, chat_id, reply_markup, **kwargs):
            if "Опишите еду" in text:
                raise TelegramBadRequest(
                    SendMessage(chat_id=chat_id, text=text), "BUTTON_DATA_INVALID"
                )
            return await super().send_message(
                text=text, chat_id=chat_id, reply_markup=reply_markup, **kwargs
            )

    chat = RejectHome()
    assert send(factory, "start", "/start") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    message_id = chat.active
    assert "Не удалось показать экран" in chat.messages[message_id][0]
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.screen_job().status == "recovered"
        assert app.presentation.screen["name"] == "recovery"
        assert any(
            row.data.get("result") == "recovered" for row in db.scalars(app.records("diagnostic"))
        )
    assert notification_tap(factory, chat.button("recover"), message_id, "emergency-home") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "recovery"
    assert click(factory, "feedback-from-recovery", "feedback") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    assert send(factory, "report-from-recovery", "Проверка") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    assert click(factory, "send-from-recovery", "feedback_send") == "ok"
    deliver_jobs(factory, chat, background="feedback_ack")
    deliver_jobs(factory, chat, foreground=True)
    assert send(factory, "food-from-recovery", "Яблоко; 100; г; 52; 0,3; 0,2; 14") == "ok"
    deliver_jobs(factory, chat, foreground=True)
    assert click(factory, "confirm-from-recovery", "confirm") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert len(app.entries(app.day_at(NOW))) == 1
        assert app.presentation.screen["name"] == "today"


def test_serialization_failure_cancels_abandoned_draft(factory, monkeypatch):
    from nutrium.screens import Screen

    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.reserve_food("pending-task")
        draft = app.new_food([FOOD], reservation="pending-task")
        draft_id = draft.id
        app.show("draft", id=draft_id, back={"name": "today"}, fresh=True)
    monkeypatch.setattr("nutrium.worker.render", lambda *args: Screen(text=None, buttons=[[None]]))
    chat = Chat()
    deliver_jobs(factory, chat, foreground=True)
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "recovery"
        assert app.screen_job().status == "recovered"
        assert db.get(Draft, draft_id).state == "canceled"
        assert app.record("quota", "pending-task").data["state"] == "released"
        assert not app.entries(app.day_at(NOW))


def test_corrupt_notification_and_screen_do_not_poison_start(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.record(
            "notification", "broken", {"generation": app.account.generation, "buttons": [[None]]}
        )
        app.presentation.screen = ["invalid"]
    assert send(factory, "recover-corruption", "/start") == "ok"
    chat = Chat()
    deliver_jobs(factory, chat, foreground=True)
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "today"
        assert app.screen_job().status == "done"
        assert not app.notification_buttons()


def test_mixed_training_preserves_explicit_workload():
    from nutrium.inputs import training_details

    result = training_details(
        "два раза в неделю по 90 минут плаваю и делаю подтягивания с отягощением", direct=False
    )
    assert (
        result["training_kind"],
        result["strength"],
        result["training_sessions"],
        result["training_minutes"],
    ) == ("mixed", True, 2, 90)


def test_voice_quota_is_reserved_before_transcription_and_charged_on_manual_confirmation(
    factory, monkeypatch
):
    from pydantic import SecretStr

    from nutrium.integrations import Outcome

    settings = PILOT.model_copy(update={"polza_key": SecretStr("fixture"), "food_quota": 1})
    enroll(factory, settings)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    chat = Chat()
    chat.files["voice"] = b"OggSfixture"
    calls = []

    def transcribe(settings, blob):
        calls.append(blob)
        return Outcome("Яблоко; 100; г; 52; 0,3; 0,2; 14", {"result": "ok", "category": "voice"})

    monkeypatch.setattr("nutrium.worker.transcribe", transcribe)
    for key in ("voice-first", "voice-exhausted"):
        assert (
            handle_event(factory, settings, OWNER, key, NOW, voice={"file": "voice", "duration": 8})
            == "ok"
        )
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "voice", Job.key == key))
            job_id, owner = job.id, job.owner
        asyncio.run(run_job(factory, settings, chat, job_id, owner))
        if key == "voice-first":
            with factory() as db:
                app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
                assert app.record("quota", key).data["state"] == "reserved"
            assert click(factory, "voice-confirm", "confirm", settings=settings) == "ok"
    assert calls == [b"OggSfixture"]
    with factory() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        assert app.record("quota", "voice-first").data["state"] == "charged"
        assert app.record("quota", "voice-exhausted") is None
        assert app.presentation.screen["name"] == "food_reply"
        assert "form:manual_food" in actions(render(app))


def test_offer_counts_declines_expiry_matching_and_idempotent_acceptance(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    bread = FOOD.change(name="Хлеб пшеничный")
    alternate = bread.change(name="Пшеничный хлеб", amount=56)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.same_meal(bread.snapshot(), alternate.snapshot())
        assert not app.same_meal(
            bread.snapshot(), bread.change(name="Хлеб пшеничный ржаной").snapshot()
        )
        app.now = NOW - timedelta(days=8)
        app.record_food([bread.snapshot()], day=app.day_at(app.now))
        app.now = NOW - timedelta(seconds=30)
        snapshots = [bread.snapshot()] * 3
        assert not app.record_food(snapshots, day=app.day_at(app.now)).get("offers")
        result = app.record_food([alternate.snapshot()], day=app.day_at(app.now))
        first = result["offers"][0]
        app.receipt(result)
    chat = Chat()
    deliver_jobs(factory, chat, background="meal_offer")
    message_id = chat.last
    buttons = chat.messages[message_id][1].inline_keyboard[0]
    assert [button.text for button in buttons] == ["Добавить", "Не добавлять"]
    assert buttons[0].style == "primary"
    assert "Пшеничный хлеб · 56 г" in chat.messages[message_id][0]
    assert notification_tap(factory, buttons[1].callback_data, message_id, "decline") == "ok"
    assert (
        notification_tap(factory, buttons[1].callback_data, message_id, "decline-repeat") == "stale"
    )

    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.record("meal_offer", first).data["status"] == "declined"
        for cycle in (1, 2):
            app.now = NOW + timedelta(hours=cycle)
            assert not app.record_food([bread.snapshot()] * 9, day=app.day_at(app.now)).get(
                "offers"
            )
            result = app.record_food([alternate.snapshot()], day=app.day_at(app.now))
            (offer_id,) = result["offers"]
            offer = app.record("meal_offer", offer_id)
            if cycle == 1:
                offer.data = {**offer.data, "status": "declined", "answered": app.now.isoformat()}
            else:
                assert offer.data["food"]["amount"] == 56
                assert not app.record_food([bread.snapshot()], day=app.day_at(app.now)).get(
                    "offers"
                )
                app.receipt(result)
    later = NOW + timedelta(hours=2)
    monkeypatch.setattr("nutrium.worker.now", lambda: later)
    deliver_jobs(factory, chat, background="meal_offer")
    message_id = chat.last
    button = chat.messages[message_id][1].inline_keyboard[0][0]
    for key, expected in (("offer-accept", "ok"), ("offer-accept-repeat", "stale")):
        assert (
            handle_event(
                factory,
                PILOT,
                OWNER,
                key,
                later,
                callback_data=button.callback_data,
                message_id=message_id,
                bot_message=True,
            )
            == expected
        )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, later)
        (saved,) = db.scalars(select(SavedMeal)).all()
        assert saved.data["name"] == "Пшеничный хлеб" and saved.data["amount"] == 56
        assert not app.record_food([bread.snapshot()], day=app.day_at(app.now)).get("offers")
        app.apply_meal({"meal_id": saved.id, "base": saved.version, "delete": True})
        assert not app.record_food([bread.snapshot()] * 10, day=app.day_at(app.now)).get("offers")


def test_discontinued_survey_jobs_and_buttons_are_retired(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.show("today")
        state = {"name": "survey"}
        app.acknowledge("tester_survey", state, sources=())
        notice = app.record(
            "notification",
            "f" * 32,
            {
                "generation": app.account.generation,
                "state": state,
                "buttons": [[("0", "0")]],
                "message_id": 123,
            },
        )
        assert not app.notification_is_open(notice)
        app.retire_obsolete_notifications()
        assert notice.data["message_id"] is None
        revision = app.presentation.revision

    chat = Chat()
    deliver_jobs(factory, chat, background="survey")
    assert not chat.messages
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.revision == revision
        assert db.scalar(select(Job.status).where(Job.key == "tester_survey")) == "canceled"


def test_rolling_quota_boundary_and_manual_button(factory):
    config = PILOT.model_copy(update={"food_quota": 1})
    enroll(factory, config)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        reservation = app.reserve_food("charged")
        app.finish_reservation("charged", "charged")
        assert app.reserve_food("charged").id == reservation.id
        app.now = NOW + timedelta(hours=6, seconds=-1)
        with pytest.raises(RuleError, match="в 21:00 по местному времени"):
            app.reserve_food("early")
        app.now += timedelta(seconds=1)
        app.reserve_food("exact")
        app.finish_reservation("exact", "released")
        assert app.reserve_food("retry").data["state"] == "reserved"
        result = render(app, {"name": "food_reply", "reply": "error", "manual": True})
        assert "form:manual_food" in actions(result)


def test_reminder_keeps_screen_and_removes_button_after_weight(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        app.account.settings = {
            **app.account.settings,
            "weight": {
                "enabled": True,
                "hour": 15,
                "minute": 0,
                "since": (NOW - timedelta(days=1)).isoformat(),
            },
        }
        app.show("settings")
        day = app.day_at(NOW)
        app.acknowledge(
            "reminder-regression",
            {
                "name": "today",
                "reminder": {"day": day.id, "scheduled": NOW.isoformat()},
            },
        )
        revision, owner = app.presentation.revision, app.owner
        db.flush()
        job_id = db.scalar(select(Job.id).where(Job.key == "reminder-regression"))
    chat = Chat()
    asyncio.run(run_job(factory, PILOT, chat, job_id, owner))
    message_id = chat.last
    (row,) = chat.messages[message_id][1].inline_keyboard
    (weight,) = row
    assert weight.text == "Записать вес" and weight.style == "primary"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert (
            app.presentation.revision == revision and app.presentation.screen["name"] == "settings"
        )
    assert notification_tap(factory, weight.callback_data, message_id, "reminder-tap") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert "form:weight" not in actions(render(app))
        assert not app.entries(app.day_at(NOW))
    assert send(factory, "record-reminder-weight", "75.5") == "ok"
    assert notification_tap(factory, weight.callback_data, message_id, "reminder-again") == "stale"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "today"
        assert "form:weight" not in actions(render(app))
        assert [row.data["value"] for row in app.entries(app.day_at(NOW))] == [75.5]
        cleanup = db.scalar(select(Job).where(Job.key == f"keyboard:{message_id}"))
        assert cleanup.data["keyboard_only"]
        cleanup_id = cleanup.id
    asyncio.run(run_job(factory, PILOT, chat, cleanup_id, owner))
    assert chat.messages[message_id][1] is None


def test_history_pages_and_repeat_preview_are_ordered_editable_and_idempotent(factory):
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        day = app.day_at(NOW)
        ids = []
        for i in range(9):
            app.now = NOW + timedelta(seconds=i)
            ids.extend(app.record_food([FOOD.change(amount=100 + i).snapshot()], day=day)["ids"])
        app.show("diary")
        first = render(app)
        second = render(app, {"name": "diary", "offset": 7})
        assert first.text == "Нажмите на запись, чтобы управлять ею."
        assert [a[6:] for row in first.buttons for _, a in row if a.startswith("entry:")] == ids[
            ::-1
        ][:7]
        assert [a[6:] for row in second.buttons for _, a in row if a.startswith("entry:")] == ids[
            ::-1
        ][7:]
        original = ids[-1]
    assert click(factory, "open-original", f"entry:{original}") == "ok"
    assert click(factory, "repeat", "repeat_entry") == "ok"
    assert click(factory, "cancel-repeat", "cancel") == "ok"
    with factory() as db:
        assert len(db.scalars(select(Entry)).all()) == 9
    assert click(factory, "repeat-again", "repeat_entry") == "ok"
    assert send(factory, "change-portion", "150 г") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        draft = app.owned(Draft, app.presentation.screen["id"])
        assert draft.data["items"][0]["amount"] == 150
        payload = f"{app.presentation.revision}~ok:{draft.version}"
        message_id = app.presentation.message_id
    assert notification_tap(factory, payload, message_id, "confirm-repeat") == "ok"
    assert notification_tap(factory, payload, message_id, "stale-confirm-repeat") == "stale"
    with factory() as db:
        assert len(db.scalars(select(Entry)).all()) == 10
        assert db.get(Entry, original).data["amount"] == 108


def test_long_callbacks_are_omitted_from_both_telegram_paths():
    from nutrium.screens import Screen

    screen = Screen(
        buttons=[[("Длинная", "é" * 33), ("Короткая", "today")]],
        action_links=[("Длинная ссылка", "я" * 33), ("Короткая ссылка", "legal")],
    )
    assert [
        button.callback_data for row in keyboard(screen, 1).inline_keyboard for button in row
    ] == ["1~today", "1~legal"]
    assert 'data="1~legal"' in rich(screen, 1).html
    assert "Длинная ссылка" not in rich(screen, 1).html


@pytest.mark.parametrize(
    ("routine", "training_kind", "resistance", "protein"),
    [
        ("Работаю сидя. Тренировок нет.", None, False, 90),
        ("Работаю сидя. Плаваю два раза в неделю по 90 минут.", "swimming", False, 120),
        ("Работаю сидя. Тренируюсь два раза в неделю по 90 минут.", "other", False, 120),
        ("Работаю сидя. Силовые два раза в неделю по 90 минут.", "strength", True, 150),
    ],
)
def test_onboarding_training_branches_from_text(
    factory, routine, training_kind, resistance, protein
):
    assert send(factory, "start", "/start") == "ok"
    assert click(factory, "pilot", "pilot_continue") == "ok"
    assert click(factory, "onboard", "onboard") == "ok"
    assert send(factory, "profile", "20 лет, пол мужской, рост 187, вес 75 кг") == "ok"
    assert send(factory, "routine", routine) == "ok"
    from nutrium.onboarding import onboarding_step

    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        if training_kind == "other":
            assert onboarding_step(app, app.account.questionnaire)[2] == "strength"
            assert "Пропустить" in render(app).buttons[1][0][0]
        else:
            assert onboarding_step(app, app.account.questionnaire)[2] == "goal"
    if training_kind == "other":
        assert click(factory, "skip-strength", "ob:skip") == "ok"
    assert click(factory, "gain", "ob:gain") == "ok"
    assert click(factory, "zone", "ob:novosibirsk") == "ok"
    assert click(factory, "risk", "ob:none") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        plain = render(app).plain_text()
        assert " (оценка)" not in plain and "Тренировки · тренировки" not in plain
    assert click(factory, "confirm", "ob:confirm") == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.profile.training_kind == training_kind
        assert app.profile.resistance_training is resistance
        assert app.target().protein == protein


def test_onboarding_voice_preserves_deliberate_resistance_with_another_sport(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium.integrations import Outcome
    from nutrium.onboarding import ProfileExtraction, onboarding_step

    config = PILOT.model_copy(update={"polza_key": SecretStr("fixture")})
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    assert send(factory, "start", "/start", settings=config) == "ok"
    assert click(factory, "pilot", "pilot_continue", settings=config) == "ok"
    assert click(factory, "onboard", "onboard", settings=config) == "ok"
    assert (
        send(factory, "profile", "20 лет, пол мужской, рост 187, вес 75 кг", settings=config)
        == "ok"
    )

    audio = "Работаю сидя. Скалолазание два раза в неделю по 90 минут, делаю подтягивания с отягощением."

    def transcribe(settings, blob):
        assert blob == b"OggSfixture"
        return Outcome(audio, {"result": "ok", "category": "voice"})

    def model(settings, category, payload):
        assert category == "profile" and payload["text"] == audio
        return Outcome(
            ProfileExtraction(
                activity="low",
                training_kind="mixed",
                training_label="скалолазание",
                training_sessions=2,
                training_minutes=90,
                training_intensity="vigorous",
                strength=True,
            ),
            {"result": "ok", "category": "profile"},
        )

    monkeypatch.setattr("nutrium.worker.transcribe", transcribe)
    monkeypatch.setattr("nutrium.worker.polza", model)
    chat = Chat()
    chat.files["voice"] = b"OggSfixture"
    assert (
        handle_event(
            factory,
            config,
            OWNER,
            "voice",
            NOW,
            voice={"file": "voice", "duration": 8, "size": len(chat.files["voice"])},
        )
        == "ok"
    )
    for kind in ("voice", "profile"):
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == kind))
            job_id, owner = job.id, job.owner
        asyncio.run(run_job(factory, config, chat, job_id, owner))
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire)[2] == "goal"
        assert not db.scalars(app.records("quota")).all()
    for key, action in (
        ("gain", "ob:gain"),
        ("zone", "ob:novosibirsk"),
        ("risk", "ob:none"),
        ("confirm", "ob:confirm"),
    ):
        assert click(factory, key, action, settings=config) == "ok"
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert app.profile.resistance_training
        assert app.profile.training_kind == "mixed"
        assert app.profile.training_label == "скалолазание"
        assert app.profile.training_sessions == 2 and app.profile.training_minutes == 90
        assert app.target().protein == 150
