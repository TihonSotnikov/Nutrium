import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.methods import EditMessageText, SendRichMessage
from sqlalchemy import select
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.config import Settings
from nutrium.controller import handle_event
from nutrium.integrations import Outcome, polza, product_lookup
from nutrium.presentation import TelegramDiary as Diary
from nutrium.recognition import FoodCandidate, FoodRecognition, Label
from nutrium.screens import Screen, render
from nutrium.storage import Draft, Job
from nutrium.telegram import deliver, keyboard, remove_old, rich
from nutrium.worker import (
    claim,
    cleanup_screen,
    finish_recognition,
    prepare_recognition,
    run_job,
    send_screen,
)


def test_polza_structured_route_and_cost():
    def respond(request):
        posted = json.loads(request.content)
        assert str(request.url) == "https://polza.ai/api/v1/chat/completions"
        assert posted["model"] == "openai/gpt-6-luna"
        assert posted["response_format"] == {"type": "json_object"}
        assert posted["messages"][1]["content"][1]["image_url"]["url"].startswith(
            "data:image/jpeg;"
        )
        body = FoodRecognition(
            candidates=[FoodCandidate(kind="food", foods=[FOOD], estimated=True)]
        )
        return httpx.Response(
            200,
            json={
                "usage": {"cost_rub": 0.12, "prompt_tokens": 21},
                "choices": [{"message": {"content": body.model_dump_json()}}],
            },
        )

    outcome = polza(
        Settings(polza_key="synthetic"),
        "food",
        {"text": "Оцени порцию"},
        b"example image",
        transport=httpx.MockTransport(respond),
    )
    assert outcome.value.candidates[0].estimated
    assert outcome.metrics["cost_rub"] == 0.12


def test_catalog_preserves_missing_values():
    def respond(request):
        assert request.url.path.endswith("/4006381333931.json")
        return httpx.Response(
            200,
            json={
                "product": {
                    "product_name_ru": "Йогурт",
                    "nutriments": {
                        "energy-kcal_100g": 250,
                        "proteins_100g": 10,
                        "carbohydrates_100g": 20,
                    },
                }
            },
        )

    label, status = product_lookup(
        Settings(catalog_enabled=True), "4006381333931", transport=httpx.MockTransport(respond)
    )
    assert status == "incomplete"
    assert label.pending()["nutrition"] == {"kcal": 250, "protein": 10, "fat": None, "carbs": 20}


def resolve_model(factory, config, update, action, *, reserve=True):
    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.kind == "recognize", Job.key == update))
    assert claim(factory, config, key, OWNER) == "recognize"
    assert prepare_recognition(factory, config, OWNER, key, reserve=reserve)
    finish_recognition(
        factory,
        config,
        OWNER,
        key,
        Outcome(FoodRecognition(candidates=[action]), {"result": "ok"}),
        None,
        1,
    )
    return key


def test_food_clarification_reuses_quota(factory, monkeypatch):
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    config = Settings(pilot=True, allowlist=str(OWNER), polza_key="synthetic", food_quota=1)
    enroll(factory, config)
    handle_event(factory, config, OWNER, "food", NOW, raw="Съел 180 г творога и яблоко")
    task = resolve_model(
        factory,
        config,
        "food",
        FoodCandidate(
            kind="clarify",
            clarification="portion",
            foods=[FOOD.change(name="Творог", amount=180)],
        ),
    )
    with factory.begin() as db:
        app = Diary.open(db, config, OWNER, NOW)
        assert "Сколько вы съели? Напишите вес или размер порции." in render(app).plain_text()
        assert not app.entries(app.day_at(NOW))
        assert app.record("quota", task).data["state"] == "reserved"
    handle_event(factory, config, OWNER, "followup", NOW, raw="150 г")
    resolve_model(
        factory,
        config,
        "followup",
        FoodCandidate(
            kind="food", foods=[FOOD.change(name="Творог", amount=180), FOOD.change(amount=150)]
        ),
    )
    with factory.begin() as db:
        app = Diary.open(db, config, OWNER, NOW)
        draft = app.owned(Draft, app.presentation.screen["id"])
        assert len(draft.data["items"]) == 2
        app.confirm(draft.id, draft.version)
        assert len(app.entries(app.day_at(NOW))) == 2
        assert app.record("quota", task).data["state"] == "charged"
        assert len(db.scalars(app.records("quota")).all()) == 1


def test_barcode_incomplete_then_manual_has_no_model_charge(factory, monkeypatch):
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    enroll(factory)
    handle_event(factory, PILOT, OWNER, "barcode", NOW, raw="4006381333931")
    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.key == "barcode"))
    assert claim(factory, PILOT, key, OWNER) == "recognize"
    finish_recognition(
        factory, PILOT, OWNER, key, None, Label(name="Йогурт", energy=250, protein=10, carbs=20), 1
    )
    handle_event(factory, PILOT, OWNER, "amount", NOW, raw="40 г")
    handle_event(factory, PILOT, OWNER, "fat", NOW, raw="жиры=6")
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert "100 ккал" in render(app).plain_text()
        draft = app.owned(Draft, app.presentation.screen["id"])
        app.confirm(draft.id, draft.version)
        assert app.food_total(app.entries(app.day_at(NOW))).kcal == 100
        assert not db.scalars(app.records("quota")).all()


def test_rich_message_edit_then_replace_and_chart():
    screen = Screen(
        "<пример>",
        [[("Сохранить", "ok:1")], [("Назад", "back")]],
        image=b"image",
        title="Вес & рост",
        subtitle="30 дней",
        sections=[("Изменение", "76 → 75 кг")],
        styles={"ok:1": "success"},
        image_alt='График "вес"',
    )
    rich_message = rich(screen)
    assert "<h3>Вес &amp; рост</h3>" in rich_message.html
    assert "&lt;пример&gt;" in rich_message.html
    assert "<h4>Изменение</h4>" in rich_message.html
    assert 'alt="График &quot;вес&quot;"' in rich_message.html
    assert rich_message.media[0].id == "chart"
    save, back = (row[0] for row in keyboard(screen, 9).inline_keyboard)
    assert (save.callback_data, save.style) == ("9~ok:1", "success")
    assert (back.callback_data, back.style) == ("9~back", None)

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def edit_message_text(self, **kwargs):
            raise TelegramBadRequest(EditMessageText(chat_id=1, text="x"), "Cannot edit")

        async def send_rich_message(self, **kwargs):
            assert kwargs["chat_id"] == 1
            assert kwargs["rich_message"].media
            return SimpleNamespace(message_id=52)

    assert asyncio.run(deliver(Bot(), 1, 51, 9, screen)) == 52


def test_delivery_uncertainty_does_not_send_twice(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        key = db.scalar(select(Job.id).where(Job.kind == "screen"))
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.presentation.screen = {**app.presentation.screen, "_visible_menu": "today::"}

    class Bot:
        async def edit_message_text(self, **kwargs):
            raise TelegramNetworkError(EditMessageText(chat_id=1, text="x"), "Network error")

    assert claim(factory, PILOT, key, OWNER) == "screen"
    asyncio.run(send_screen(factory, PILOT, Bot(), OWNER, key))
    with factory() as db:
        assert db.get(Job, key).status == "uncertain"
    assert claim(factory, PILOT, key, OWNER) is None


@pytest.mark.parametrize("initial_screen", ["start", "onboard"])
def test_start_recovers_unfinished_questionnaire_after_block(factory, monkeypatch, initial_screen):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    saved = {"birth": "1996-11-25", "risk": None}
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.account.questionnaire = saved
        app.presentation.screen = {"name": initial_screen, "_visible_menu": f"{initial_screen}::"}

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        def __init__(self):
            self.blocked = True
            self.sent = []

        async def send_rich_message(self, **kwargs):
            assert kwargs["chat_id"] == OWNER
            if self.blocked:
                raise TelegramForbiddenError(SendRichMessage(**kwargs), "Bot was blocked")
            self.sent.append(kwargs)
            return SimpleNamespace(message_id=101)

        async def edit_message_text(self, **kwargs):
            pytest.fail("A /start response must appear as a new message")

    def send_start(update):
        assert handle_event(factory, PILOT, OWNER, update, NOW, raw="/start") == "ok"
        with factory() as db:
            app = Diary.open(db, PILOT, OWNER, NOW)
            key = db.scalar(select(Job.id).where(Job.key == str(app.presentation.revision)))
        assert claim(factory, PILOT, key, OWNER) == "screen"
        asyncio.run(send_screen(factory, PILOT, bot, OWNER, key))
        with factory() as db:
            return db.get(Job, key).status

    bot = Bot()
    assert send_start("blocked") == "failed"
    bot.blocked = False
    assert send_start("unblocked") == "done"
    assert len(bot.sent) == 1
    buttons = {
        button.text: button.callback_data
        for row in bot.sent[0]["reply_markup"].inline_keyboard
        for button in row
    }
    assert "<h3>Сегодня · 25 ноября<br>&#160;</h3>" in bot.sent[0]["rich_message"].html
    click = {"callback_data": buttons["Продолжить анкету"], "message_id": 101}
    assert handle_event(factory, PILOT, OWNER, "choose", NOW, **click) == "ok"
    assert handle_event(factory, PILOT, OWNER, "repeat-tap", NOW, **click) == "stale"
    with factory() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert app.profile is not None
        assert app.presentation.screen["name"] == "onboard"
        assert app.account.questionnaire == saved
        assert "пол для расчёта" in render(app).plain_text()


def test_single_window_routes_follow_delivered_menu(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    calls = []
    sent = 100

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def send_rich_message(self, **kwargs):
            nonlocal sent
            assert kwargs["protect_content"] and kwargs["disable_notification"]
            sent += 1
            calls.append(("send", sent))
            return SimpleNamespace(message_id=sent)

        async def edit_message_text(self, **kwargs):
            calls.append(("edit", kwargs["message_id"]))

        async def delete_message(self, chat_id, message_id):
            assert chat_id == OWNER
            calls.append(("delete", message_id))

    def state():
        with factory() as db:
            app = Diary.open(db, PILOT, OWNER, NOW)
            return app.presentation.message_id, app.presentation.revision, app.presentation.screen

    def tap(action, *, observed=None):
        message_id, revision, _ = observed or state()
        return handle_event(
            factory,
            PILOT,
            OWNER,
            f"{revision}:{action}:{message_id}",
            NOW,
            callback_data=f"{revision}~{action}",
            message_id=message_id,
        )

    def queued():
        _, revision, _ = state()
        with factory() as db:
            return db.scalar(select(Job.id).where(Job.kind == "screen", Job.key == str(revision)))

    def send_current():
        key = queued()
        assert claim(factory, PILOT, key, OWNER) == "screen"
        asyncio.run(send_screen(factory, PILOT, Bot(), OWNER, key))
        with factory() as db:
            cleanup = db.scalar(
                select(Job.id).where(Job.kind == "screen_cleanup", Job.status == "ready")
            )
        if cleanup:
            assert claim(factory, PILOT, cleanup, OWNER) == "screen_cleanup"
            asyncio.run(cleanup_screen(factory, PILOT, Bot(), OWNER, cleanup))

    send_current()
    home = state()
    assert calls == [("send", 101), ("delete", 100)]

    assert tap("diary") == "ok"
    superseded = queued()
    # The desired diary screen can change before it is delivered.
    assert handle_event(factory, PILOT, OWNER, "menu", NOW, raw="/menu") == "ok"
    assert claim(factory, PILOT, superseded, OWNER) is None
    send_current()
    assert calls[-2:] == [("send", 102), ("delete", 101)]

    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        day = app.day_at(NOW).id
    assert tap(f"prev:{day}") == "ok"
    send_current()
    assert calls[-1] == ("edit", 102)
    previous_day = state()[2]["day"]

    assert tap("more") == "ok"
    send_current()
    assert calls[-2:] == [("send", 103), ("delete", 102)]
    assert tap("back") == "ok"
    send_current()
    assert calls[-2:] == [("send", 104), ("delete", 103)]
    assert state()[2]["day"] == previous_day

    assert tap("stats", observed=home) == "stale"
    send_current()
    assert calls[-1] == ("edit", 104)
    assert state()[2]["name"] == "diary"
    assert state()[2]["stale"]

    assert tap("today") == "ok"
    send_current()
    assert tap("settings") == "ok"  # Previously visible on the Today keyboard.
    send_current()
    assert state()[2]["name"] == "settings"
    for action in ("today", "stats", "chart:kcal"):
        assert tap(action) == "ok"
        send_current()
    chart = state()[0]
    assert tap("range:7") == "ok"
    send_current()
    assert tap("chart:protein") == "ok"
    send_current()
    assert calls[-2:] == [("edit", chart), ("edit", chart)]
    assert (state()[2]["metric"], state()[2]["period"]) == ("protein", 7)


def test_recover_replacement_when_telegram_response_was_lost(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.show("diary")
        revision = app.presentation.revision
        key = db.scalar(select(Job.id).where(Job.kind == "screen", Job.key == str(revision)))

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def send_rich_message(self, **kwargs):
            raise TelegramNetworkError(EditMessageText(chat_id=1, text="x"), "Lost response")

    assert claim(factory, PILOT, key, OWNER) == "screen"
    asyncio.run(send_screen(factory, PILOT, Bot(), OWNER, key))
    assert (
        handle_event(
            factory,
            PILOT,
            OWNER,
            "visible-new-window",
            NOW,
            callback_data=f"{revision}~form:food",
            message_id=101,
            bot_message=True,
        )
        == "stale"
    )
    with factory() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert app.presentation.message_id == 101
        assert app.presentation.screen["name"] == "diary"
        assert app.presentation.screen["_visible_menu"] == "diary::"
        assert db.get(Job, key).status == "done"
        cleanup = db.scalar(select(Job).where(Job.kind == "screen_cleanup"))
        assert cleanup.data == {"message_id": 100}


def test_cleanup_retries_telegram_rate_limit(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.retire_screen(51)
        key = db.scalar(select(Job.id).where(Job.kind == "screen_cleanup"))

    class Bot:
        async def delete_message(self, chat_id, message_id):
            raise TelegramRetryAfter(EditMessageText(chat_id=1, text="x"), "Rate limit", 2)

    assert claim(factory, PILOT, key, OWNER) == "screen_cleanup"
    asyncio.run(cleanup_screen(factory, PILOT, Bot(), OWNER, key))
    with factory() as db:
        job = db.get(Job, key)
        assert job.data == {"message_id": 51}
        assert job.status == "ready"
        assert job.due == NOW + timedelta(seconds=3)


def test_delete_fallback_disables_previous_keyboard():
    class Bot:
        async def delete_message(self, chat_id, message_id):
            raise TelegramBadRequest(EditMessageText(chat_id=1, text="x"), "Cannot delete")

        async def edit_message_reply_markup(self, **kwargs):
            assert kwargs == {"chat_id": 1, "message_id": 2}

    asyncio.run(remove_old(Bot(), 1, 2))


def test_chart_image(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.measure(app.day_at(NOW), "weight", 76.2)
        screen = render(app, {"name": "chart", "metric": "weight", "period": 7})
        assert screen.image.startswith(b"\x89PNG\r\n\x1a\n")


def test_first_save_during_onboarding_and_skip_reminders(factory):
    settings = Settings(pilot=False, polza_key="")
    actions = [
        ("menu", "/start"),
        ("callback", "onboard"),
        ("text", "Мне 30, рост 180, вес 75, мужской пол"),
        ("text", "Работаю за компьютером, каждый день гуляю, силовых нет"),
        ("callback", "ob:maintain"),
        ("text", "Новосибирск"),
        ("callback", "ob:none"),
        ("callback", "ob:confirm"),
    ]
    for i, (kind, data) in enumerate(actions):
        if kind == "callback":
            with factory.begin() as db:
                app = Diary.for_chat(db, settings, OWNER, NOW)
                app.presentation.message_id = 200
                revision = app.presentation.revision
            kwargs = {"callback_data": f"{revision}~{data}", "message_id": 200}
        else:
            kwargs = {"raw": data}
        assert handle_event(factory, settings, OWNER, i, NOW, **kwargs) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        assert app.profile.age(NOW.date()) == 30
        assert app.profile.height == 180
        assert app.profile.weight == 75
        assert app.account.trial_until == NOW + timedelta(days=10)
        assert app.target()
        assert app.account.settings["report"]["period"] == 7
        assert not app.account.settings.get("weight", {}).get("enabled")
        assert render(app).title == "Сегодня · 25 ноября"


def test_deterministic_report_delivers_once_and_keeps_the_draft(factory, monkeypatch):
    from nutrium.scheduling import next_report, queue_due
    from nutrium.storage import Record

    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.apply_settings(
            {"schedule": ["report", {"period": 7, "weekday": 6, "hour": 19, "minute": 0}]}
        )
        due = next_report(app)
        app.account.paid_until = due + timedelta(days=1)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, due)
        pending = app.new_food([FOOD])
        pending.updated = due - timedelta(minutes=5)
        app.new_food([FOOD.change(name="Груша")])
        app.show("draft", id=pending.id)
        app.measure(app.resolve_day("yesterday"), "weight", 76)
        queue_due(app)
        queue_due(app)
        (job,) = db.scalars(select(Job).where(Job.kind == "report")).all()
        key, snapshot_key = job.id, job.data["id"]
    monkeypatch.setattr("nutrium.worker.now", lambda: due)

    def unexpected_provider(*args, **kwargs):
        pytest.fail("Report delivery must not invoke Polza")

    monkeypatch.setattr("nutrium.worker.polza", unexpected_provider)
    delivered = []

    class Bot:
        async def edit_message_reply_markup(self, **kwargs):
            pass

        async def send_rich_message(self, **kwargs):
            if not delivered:
                assert "Отчёт" in kwargs["rich_message"].html
                assert kwargs["rich_message"].media
                assert kwargs["reply_markup"] is None
                delivered.append(201)
                return SimpleNamespace(message_id=201)
            assert any(
                button.text == "Открыть отчёт"
                and button.callback_data == f"{revision}~notify:{key}:0"
                for row in kwargs["reply_markup"].inline_keyboard
                for button in row
            )
            delivered.append(202)
            return SimpleNamespace(message_id=202)

        async def delete_message(self, *args):
            pass

    asyncio.run(run_job(factory, PILOT, Bot(), key, OWNER))
    asyncio.run(run_job(factory, PILOT, Bot(), key, OWNER))
    assert delivered == [201]
    with factory() as db:
        app = Diary.open(db, PILOT, OWNER, due)
        revision = app.presentation.revision
        active_key = app.screen_job().id
    asyncio.run(run_job(factory, PILOT, Bot(), active_key, OWNER))
    assert delivered == [201, 202]
    with factory() as db:
        app = Diary.open(db, PILOT, OWNER, due)
        assert app.presentation.screen["name"] == "draft"
        assert app.presentation.message_id == 202
        assert db.get(Record, snapshot_key).data["delivered"]
        assert db.get(Draft, pending.id).state == "open"
    assert (
        handle_event(
            factory,
            PILOT,
            OWNER,
            "report-tap",
            due,
            callback_data=f"{revision}~notify:{key}:0",
            message_id=202,
            bot_message=True,
        )
        == "ok"
    )
    with factory() as db:
        app = Diary.open(db, PILOT, OWNER, due)
        assert app.presentation.screen["back"]["id"] == pending.id
        assert db.get(Draft, pending.id).state == "open"
        assert db.get(Draft, pending.id).data["items"]
