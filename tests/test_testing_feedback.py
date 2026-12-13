import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.controller import handle_event
from nutrium.integrations import Outcome, polza
from nutrium.onboarding import ProfileExtraction, onboarding_step
from nutrium.presentation import TelegramDiary as Diary
from nutrium.recognition import FoodCandidate, FoodRecognition
from nutrium.screens import render
from nutrium.storage import Draft, Entry, Job, SavedMeal, TimeSetting
from nutrium.worker import claim, finish_onboarding, recognize, run_job, send_screen

ACTIVITY = (
    "Раза 4-5 в неделю езжу в университет, там дойти до остановки минут 10, потом с остановки "
    "в вуз еще минут 10, обратно из вуза примерно также. В вузе в основном сижу, между "
    "кабинетами могу типо раза 3 перейти. В остальном в целом скорее малоактивный образ жизни, "
    "но не полностью сидячий. Два раза в неделю силовые по часа полтора, довольно интенсивные."
)


def send(factory, key, raw, *, settings=PILOT, source=None, photo=None):
    return handle_event(
        factory,
        settings,
        OWNER,
        key,
        NOW,
        raw=raw,
        photo=photo,
        source_ids=(source,) if source else (),
    )


def click(factory, key, action, *, settings=PILOT):
    with factory.begin() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        if app.presentation.message_id is None:
            app.presentation.message_id = 100
        message_id, revision = app.presentation.message_id, app.presentation.revision
        if action == "confirm":
            draft = app.owned(Draft, app.presentation.screen["id"])
            action = f"ok:{draft.version}"
    return handle_event(
        factory,
        settings,
        OWNER,
        key,
        NOW,
        callback_data=f"{revision}~{action}",
        message_id=message_id,
    )


def actions(screen):
    return {action for row in screen.buttons for _, action in row}


def cleanup_keys(db):
    return set(db.scalars(select(Job.key).where(Job.kind == "screen_cleanup")))


def test_first_onboarding_with_reported_input_and_target(factory):
    assert send(factory, "start", "/start") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        intro = render(app)
        assert intro.title == "Пилотное тестирование Nutrium"
        assert actions(intro) == {"pilot_continue", "feedback"}
    assert click(factory, "intro", "pilot_continue") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        welcome = render(app)
        assert {"onboard", "how", "feedback"} == actions(welcome)
        assert all(word in welcome.plain_text() for word in ("Фото", "вес"))
        assert ("голос" in welcome.plain_text()) == PILOT.voice_available
    assert click(factory, "how", "how") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert "DRI 2023" in render(app).plain_text()
        assert {"back", "feedback"} == actions(render(app))
    assert click(factory, "back", "back") == "ok"
    assert click(factory, "onboard", "onboard") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        age = render(app)
        assert age.emphasis == "Сколько вам лет?"
        assert "Этап 1 из 6" in age.subtitle and not age.bar
        assert actions(age) == {"cancel", "feedback"}
    assert send(factory, "age", "20 лет, пол мужской, рост 187, вес 75 кг", source=121) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire) == (3, 6, "activity")
        assert "шаги" in render(app).text
    assert send(factory, "activity", ACTIVITY, source=122) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire) == (4, 6, "goal")
        assert app.account.questionnaire["strength_sessions"] == 2
        assert app.account.questionnaire["activity"] == "low"
        assert {"121", "122"} <= cleanup_keys(db)
    assert click(factory, "goal", "ob:lose") == "ok"
    assert click(factory, "zone", "ob:novosibirsk") == "ok"
    assert click(factory, "risk", "ob:none") == "ok"
    assert click(factory, "finish", "ob:confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.config_at(NOW).zone == "Asia/Novosibirsk"
        assert render(app).title.startswith("Сегодня")
        assert "form:weight" in actions(render(app))
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.profile.strength_sessions == 2
        assert app.target().kcal == 2734 and app.target().protein == 165
        assert app.account.questionnaire is None
        assert db.scalar(select(Job.id).where(Job.key == "guide")) is None


def test_repeat_can_cancel_and_profile_supports_single_field(factory):
    enroll(factory)
    assert send(factory, "weight", "Вес 77 кг", source=115) == "ok"
    assert click(factory, "settings", "settings") == "ok"
    assert click(factory, "profile", "onboard") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        profile, target = app.account.profile, app.account.active_target
        assert app.presentation.screen["name"] == "profile" and app.account.questionnaire is None
    assert click(factory, "restart", "restart") == "ok"
    assert send(factory, "combined", "20 лет, пол мужской, рост 187, вес 75 кг", source=121) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire)[2] == "activity"
        assert actions(render(app)) == {"cancel", "feedback"}
    assert click(factory, "cancel", "cancel") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.account.profile == profile and app.account.active_target == target
        assert app.account.questionnaire is None and app.latest_weight() == 77
    assert click(factory, "height", "ob_edit:height") == "ok"
    assert send(factory, "height-input", "181 см", source=125) == "ok"
    assert click(factory, "apply", "profile_confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.profile.height == 181 and app.latest_weight() == 77
        assert "125" in cleanup_keys(db)
        assert "onboard" not in actions(render(app))


def test_cancel_repeat_ignores_late_profile_result(factory, monkeypatch):
    settings = PILOT.model_copy(update={"polza_key": SecretStr("test")})
    enroll(factory, settings)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    assert click(factory, "settings", "settings", settings=settings) == "ok"
    assert click(factory, "profile", "onboard", settings=settings) == "ok"
    assert click(factory, "restart", "restart", settings=settings) == "ok"
    assert (
        send(factory, "age", "20 лет, пол мужской, рост 187, вес 75 кг", settings=settings) == "ok"
    )
    assert (
        send(factory, "activity", "Работаю в университете", settings=settings, source=250) == "ok"
    )
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        screen = render(app)
        assert screen.temporary and actions(screen) == {"cancel", "feedback"}
        profile = app.account.profile
        job_id = db.scalar(select(Job.id).where(Job.kind == "profile"))
    assert claim(factory, settings, job_id, OWNER) == "profile"
    assert send(factory, "cancel", "/cancel", settings=settings) == "ok"
    finish_onboarding(
        factory,
        settings,
        OWNER,
        job_id,
        Outcome(ProfileExtraction(activity="low"), {"result": "ok", "category": "profile"}),
        1,
    )
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        assert app.account.questionnaire is None and app.account.profile == profile
        assert app.presentation.screen["name"] == "profile"
        assert "250" not in cleanup_keys(db)


def test_limited_mode_survives_removal_of_voluntary_option(factory):
    enroll(factory)
    assert click(factory, "settings", "settings") == "ok"
    assert click(factory, "removed-callback", "personal_off") == "error"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.target() and all(
            "без целей" not in label for row in render(app).buttons for label, _ in row
        )
    assert send(factory, "risk", "Я беременна") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.mode == "tracker" and app.profile.risk == "pregnancy"
        assert app.target() is None and "diary" in actions(render(app))


def test_dish_flow_consumes_trigger_and_keeps_legacy_manual_input(factory):
    enroll(factory)
    assert send(factory, "trigger", "Можешь записать мое блюдо?", source=203) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        screen = render(app)
        assert screen.title == "Новое блюдо"
        assert "Творог" not in screen.text and "фото" in screen.text
        assert "203" not in cleanup_keys(db)
    assert send(factory, "food", "Коктейль; 1; порц.; 250; 32; 8; 14", source=204) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        screen = render(app)
        assert screen.title == "Коктейль" and "250 ккал" in screen.plain_text()
        assert "примерн" not in screen.text and "revise" not in actions(screen)
        assert "прямо в чат" in screen.hint
    assert click(factory, "save", "confirm") == "ok"
    with factory() as db:
        assert db.scalar(select(SavedMeal)).data["name"] == "Коктейль"
        assert {"203", "204"} <= cleanup_keys(db)


def test_named_dish_routes_to_recipe_recognition_without_needing_intent_inference(
    factory, monkeypatch
):
    settings = PILOT.model_copy(update={"polza_key": SecretStr("test")})
    enroll(factory, settings)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    name = "протеиновый коктейль на молоке"
    description = "Там 30 грамм сывороточного протеина + 250 мл молока 2.5%"

    def model(_settings, category, payload, _images):
        assert category == "food" and payload["entry_mode"] == "meal"
        assert payload["meal_name"] == name and payload["text"] == description
        portion = FOOD.change(name="Коктейль", amount=1, unit="serving", serving_mass=280)
        return Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[portion])]),
            {"result": "ok", "category": "food"},
        )

    monkeypatch.setattr("nutrium.worker.polza", model)
    assert (
        send(
            factory,
            "create",
            f"Добавь блюдо «{name}». {description}",
            settings=settings,
            source=207,
        )
        == "ok"
    )
    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.kind == "recognize"))
    assert claim(factory, settings, key, OWNER) == "recognize"
    asyncio.run(recognize(factory, settings, Bot(), OWNER, key))
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        screen = render(app)
        assert screen.title == name and "280 г" in screen.plain_text()
        assert "приблизительн" not in screen.text
    assert click(factory, "save", "confirm", settings=settings) == "ok"
    with factory() as db:
        assert db.scalar(select(SavedMeal)).data["name"] == name
        assert "207" in cleanup_keys(db)


def test_food_history_edit_and_move_through_chat(factory):
    enroll(factory)
    assert send(factory, "food", "Яблоко; 100; г; 52; 0,3; 0,2; 13,8", source=211) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        preview = render(app)
        assert "Яблоко · 100 г\n\n52 ккал" in preview.plain_text()
        assert preview.subtitle is None and "Чтобы уточнить" in preview.hint
        assert {"feedback", "cancel", "today"} < actions(preview)
    assert click(factory, "save", "confirm") == "ok"
    assert send(factory, "weight", "Вес 75 кг", source=208) == "ok"
    assert click(factory, "history", "diary") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        entry = db.scalar(select(Entry).where(Entry.kind == "food"))
        entry_id = entry.id
        screen = render(app)
        assert "История · " in screen.title and "Яблоко" not in screen.plain_text()
        assert [f"entry:{entry_id}"] == [
            item for item in actions(screen) if item.startswith("entry:")
        ]
        assert {"back", "today"} <= actions(screen)
    assert click(factory, "entry", f"entry:{entry_id}") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        screen = render(app)
        assert actions(screen) == {
            "repeat_entry",
            "save_meal",
            "remove_entry",
            "back",
            "today",
            "feedback",
        }
        assert screen.subtitle is None
        assert screen.buttons[:2] == [
            [("Записать повторно", "repeat_entry")],
            [("Добавить в сохранённые блюда", "save_meal")],
        ]
        assert screen.styles == {"repeat_entry": "primary"}
    assert send(factory, "amount", "Измени количество на 60 г", source=212) == "ok"
    assert click(factory, "apply", "confirm") == "ok"
    assert click(factory, "entry-again", f"entry:{entry_id}") == "ok"
    assert send(factory, "move", "Можешь перенести запись на вчера?", source=213) == "ok"
    assert click(factory, "apply-move", "confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        entry = db.get(Entry, entry_id)
        assert entry.data["amount"] == 60 and entry.day == app.resolve_day("yesterday").id
        assert {"212", "213"} <= cleanup_keys(db)


def test_clock_controls_keep_both_pending_changes(factory):
    enroll(factory)
    assert click(factory, "settings", "settings") == "ok"
    assert click(factory, "show-clock", "form:clock") == "ok"
    assert send(factory, "city", "Новосибирск", source=221) == "ok"
    assert click(factory, "show-day", "form:day_start") == "ok"
    assert send(factory, "time", "05:30", source=222) == "ok"
    assert send(factory, "show-admin", "/admin") == "ok"
    assert click(factory, "limits", "admin_limit") == "error"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert {"back", "today"} <= actions(render(app))
        assert all(len(row) <= 3 for row in render(app).buttons)
        pending = db.scalar(select(TimeSetting).where(TimeSetting.effective > NOW))
        assert (pending.zone, pending.minute) == ("Asia/Novosibirsk", 330)
    assert click(factory, "wrong-category", "admin_limit:food:40") == "error"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert "beta_quotas" not in app.account.settings
        assert {"221", "222"} <= cleanup_keys(db)


class Bot:
    async def edit_message_reply_markup(self, **kwargs):
        pass

    def __init__(self):
        self.sent = []
        self.edits = []
        self.chat_actions = []

    async def send_rich_message(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(message_id=300 + len(self.sent))

    async def edit_message_text(self, **kwargs):
        self.edits.append(kwargs)

    async def send_chat_action(self, **kwargs):
        self.chat_actions.append(kwargs)


def test_food_processing_updates_status_and_sends_fresh_preview(factory, monkeypatch):
    settings = PILOT.model_copy(update={"polza_key": SecretStr("test")})
    enroll(factory, settings)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)

    async def image(_bot, _file):
        return b"test image", None

    def model(_settings, category, _payload, _images):
        assert category == "food"
        time.sleep(3.15)
        return Outcome(
            FoodRecognition(
                candidates=[
                    FoodCandidate(
                        kind="food",
                        foods=[FOOD],
                        uncertainty="photo_portion",
                    )
                ]
            ),
            {"result": "ok", "category": "food"},
        )

    monkeypatch.setattr("nutrium.worker.fetch_image", image)
    monkeypatch.setattr("nutrium.worker.polza", model)
    assert send(factory, "photo", "", settings=settings, source=245, photo="image") == "ok"
    bot = Bot()
    with factory() as db:
        task = db.scalar(select(Job).where(Job.kind == "recognize")).id
        app = Diary.for_chat(db, settings, OWNER, NOW)
        screen = db.scalar(select(Job).where(Job.key == str(app.presentation.revision))).id
    assert claim(factory, settings, screen, OWNER) == "screen"
    asyncio.run(send_screen(factory, settings, bot, OWNER, screen))
    assert bot.sent[0]["rich_message"].html == "<p>Обрабатываю сообщение…</p>"
    assert bot.sent[0]["reply_markup"].inline_keyboard[0][0].text == "Отмена"
    asyncio.run(run_job(factory, settings, bot, task, OWNER))
    assert len(bot.edits) == 1
    edit = bot.edits[0]
    assert edit["message_id"] == 301
    assert "Распознаю продукты…" in edit["rich_message"].html
    assert edit["reply_markup"] == bot.sent[0]["reply_markup"]
    assert not bot.chat_actions
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        preview = db.scalar(select(Job).where(Job.key == str(app.presentation.revision))).id
    assert claim(factory, settings, preview, OWNER) == "screen"
    asyncio.run(send_screen(factory, settings, bot, OWNER, preview))
    assert len(bot.sent) == 2
    assert "Вес оценён по фото" in bot.sent[-1]["rich_message"].html
    assert bot.sent[-1]["reply_markup"].inline_keyboard[0][0].text == "Записать"


def run_food_job(factory, settings, key, bot=None):
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "recognize", Job.key == key)).id
    assert claim(factory, settings, job, OWNER) == "recognize"
    asyncio.run(recognize(factory, settings, bot or Bot(), OWNER, job))
    return job


def test_photo_label_keeps_two_dumplings_and_replaces_the_card(factory, monkeypatch):
    from nutrium.recognition import Label

    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    calls = []

    async def fetch(_bot, file_id):
        return file_id.encode(), None

    def provider(_settings, _category, payload, images):
        calls.append((payload, images))
        if len(calls) == 1:
            value = FoodCandidate(
                kind="food",
                foods=[FOOD.change(name="Вареники с творогом и вишней", amount=100, item_count=2)],
                estimated=True,
            )
        else:
            value = FoodCandidate(
                kind="label",
                label=Label(
                    name="Вареники с творогом и вишней",
                    energy=194.1,
                    protein=7.96,
                    fat=2.1,
                    carbs=37.6,
                    consumed_amount=44,
                    consumed_unit="g",
                ),
            )
        actions = [value]
        if len(calls) > 1:
            actions.append(FoodCandidate(kind="food", foods=[FOOD.change(amount=88, item_count=2)]))
        return Outcome(FoodRecognition(candidates=actions), {"result": "ok", "category": "food"})

    monkeypatch.setattr("nutrium.worker.fetch_image", fetch)
    monkeypatch.setattr("nutrium.worker.polza", provider)
    assert send(factory, "plate", "", photo="plate", source=310) == "ok"
    run_food_job(factory, PILOT, "plate")
    assert (
        send(
            factory,
            "label",
            "Вот калорийность. Одна штука весит 44 грамма.",
            photo="label",
            source=311,
        )
        == "ok"
    )
    run_food_job(factory, PILOT, "label")
    assert calls[1][1] == [b"plate", b"label"]
    assert calls[1][0]["foods"][0]["item_count"] == 2
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        draft = app.owned(Draft, app.presentation.screen["id"])
        assert draft.data["items"][0]["amount"] == 88
        assert round(draft.data["items"][0]["actual"]["kcal"]) == 171
        job = db.scalar(
            select(Job).where(Job.kind == "screen", Job.key == str(app.presentation.revision))
        )
        assert job.data["fresh"]
        assert {"310", "311"} <= cleanup_keys(db)
        assert not app.entries(app.day_at(NOW))
        assert len(app.open_drafts()) == 1
    assert click(factory, "write-dumplings", "confirm") == "ok"
    with factory() as db:
        assert db.scalar(select(Entry)).data["amount"] == 88


def test_manual_goal_validation_and_feedback_remain_separate(factory):
    enroll(factory)
    request = "Я хочу теперь съедать 160 граммов белка в день и 2200 ккал."
    assert send(factory, "set-goal", request, source=315) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        draft = app.owned(Draft, app.presentation.screen["id"])
        assert draft.data["pins"] == {"kcal": 2200, "protein": 160}
        assert app.target().kcal != 2200
    assert click(factory, "commit-goal", "confirm") == "ok"
    assert click(factory, "goal-form", "form:pins") == "ok"
    assert send(factory, "bad-goal", "ккал=900") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.target().kcal == 2200
        assert app.presentation.screen["name"] == "pin_conflict"
        reason = app.presentation.screen["error"]
        assert "нужно не меньше 1298 ккал" in reason
        assert "feedback" in actions(render(app))
    assert click(factory, "give-feedback", "feedback") == "ok"
    assert send(factory, "feedback-text", "Проверьте лимит калорий", source=320) == "ok"
    assert click(factory, "submit-feedback", "feedback_send") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["error"] == reason
        review = db.scalar(app.records("feedback"))
        assert review.data["text"] == "Проверьте лимит калорий"
        assert any(
            j.data.get("background", {}).get("name") == "feedback_ack"
            for j in db.scalars(select(Job).where(Job.kind == "screen"))
        )
        assert "Отзыв отправлен" not in render(app).plain_text()
    assert send(factory, "recover", "/start", source=321) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "today"
        assert 321 in app.presentation.screen["_input_ids"]
        assert "321" not in cleanup_keys(db)


def test_barcode_with_qr_and_followup_starts_saved_recipe(factory, monkeypatch):
    from io import BytesIO

    import zxingcpp
    from PIL import Image

    from nutrium.integrations import image_data

    def code(data, fmt):
        return Image.fromarray(
            zxingcpp.write_barcode_to_image(
                zxingcpp.create_barcode(data, fmt),
                scale=4,
            )
        )

    barcode = "4670025410090"
    ean = code(barcode, zxingcpp.BarcodeFormat.EAN13)
    qr = code("https://example.com/package", zxingcpp.BarcodeFormat.QRCode)
    image = Image.new("RGB", (720, 440), "white")
    image.paste(ean, (45, 235))
    image.paste(qr, (520, 35))
    jpeg = BytesIO()
    image.save(jpeg, "JPEG", quality=53)
    encoded, decoded = image_data(jpeg.getvalue())
    assert decoded == barcode

    async def fetch(_bot, file_id):
        return (encoded, decoded) if file_id == "barcode" else (b"label", None)

    def provider(_settings, category, payload, images):
        assert category == "food" and payload["entry_mode"] == "meal"
        assert images == [b"label"] and not payload["foods"]
        assert "250 мл 2.5%" in payload["text"]
        recipe = FOOD.change(
            name="Протеиновый шейк",
            amount=1,
            unit="serving",
            basis_amount=1,
            basis_unit="serving",
            ingredients=[
                FOOD.change(name="Сывороточный протеин", amount=30),
                FOOD.change(name="Молоко 2,5%", unit="ml", basis_unit="ml", amount=250),
            ],
        )
        return Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[recipe])]),
            {"result": "ok", "category": "food"},
        )

    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    monkeypatch.setattr("nutrium.worker.fetch_image", fetch)
    monkeypatch.setattr("nutrium.worker.polza", provider)
    assert send(factory, "barcode", "", photo="barcode") == "ok"
    run_food_job(factory, PILOT, "barcode")
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert barcode in render(app).plain_text()
        assert "поиск по каталогу отключён" in render(app).plain_text()
    assert (
        send(
            factory,
            "shake",
            "Добавь в сохраненные блюда порцию этого протеина + молока 250 мл 2.5% жирности",
            photo="label",
        )
        == "ok"
    )
    run_food_job(factory, PILOT, "shake")
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        screen = render(app)
        assert "Сывороточный протеин — 30 г" in screen.plain_text()
        assert "Молоко 2,5% — 250 мл" in screen.plain_text()
        assert not db.scalar(select(SavedMeal)) and not db.scalar(select(Entry))
    assert click(factory, "save-shake", "confirm") == "ok"
    with factory() as db:
        meal = db.scalar(select(SavedMeal))
        assert len(meal.data["ingredients"]) == 2
        meal_id = meal.id
    assert click(factory, "open-shake", f"meal:{meal_id}") == "ok"
    assert click(factory, "edit-shake", "edit_meal") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert actions(render(app)) == {"cancel", "today", "feedback"}
    assert click(factory, "cancel-edit", "cancel") == "ok"
    assert click(factory, "log-shake", "use_meal") == "ok"
    with factory() as db:
        entry = db.scalar(select(Entry))
        assert entry.data["ingredients"] == db.get(SavedMeal, meal_id).data["ingredients"]


def test_voice_food_uses_recognition_and_cancellation_is_safe(factory, monkeypatch):
    from nutrium.worker import recognize_voice

    settings = PILOT.model_copy(update={"polza_key": SecretStr("synthetic")})
    enroll(factory, settings)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    calls = []

    class VoiceBot:
        async def download(self, file_id, *, destination, timeout):
            assert file_id == "voice-file" and timeout == 15
            destination.write(b"OggSfixture")

    def model(_settings, audio):
        calls.append(audio)
        return Outcome("Яблоко 100 г", {"result": "ok", "category": "voice"})

    monkeypatch.setattr("nutrium.worker.transcribe", model)
    for key, cancel in (("first-voice", True), ("second-voice", False)):
        assert (
            handle_event(
                factory,
                settings,
                OWNER,
                key,
                NOW,
                source_ids=(456,),
                voice={"file": "voice-file", "duration": 8, "size": 11},
            )
            == "ok"
        )
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "voice", Job.key == key)).id
        assert claim(factory, settings, job, OWNER) == "voice"
        if cancel:
            assert send(factory, "cancel-voice", "/cancel", settings=settings) == "ok"
        asyncio.run(recognize_voice(factory, settings, VoiceBot(), OWNER, job))
    assert calls == [b"OggSfixture"]

    def estimate(_settings, category, payload, images):
        assert category == "food"
        assert payload["text"] == "Яблоко 100 г"
        return Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[FOOD])]),
            {"result": "ok", "category": "food"},
        )

    monkeypatch.setattr("nutrium.worker.polza", estimate)
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "recognize"))
        key, owner = job.id, job.owner
    assert claim(factory, settings, key, owner) == "recognize"
    asyncio.run(recognize(factory, settings, VoiceBot(), owner, key))
    with factory() as db:
        assert not db.scalar(select(Entry))
    assert click(factory, "voice-save", "confirm", settings=settings) == "ok"
    with factory() as db:
        assert db.scalar(select(Entry)).data["name"] == FOOD.name


def test_conflicting_photo_piece_counts_ask_for_count_before_saving(factory, monkeypatch):
    enroll(factory)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    calls = []

    async def fetch(_bot, file_id):
        return file_id.encode(), None

    def provider(_settings, _category, _payload, _images):
        calls.append(True)
        result = FOOD.change(
            name="Вареники",
            amount=132 if len(calls) == 1 else 176,
            item_count=3 if len(calls) == 1 else 4,
            basis=FOOD.basis.model_copy(update={"kcal": 194.1}),
        )
        return Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[result])]),
            {"result": "ok", "category": "food"},
        )

    monkeypatch.setattr("nutrium.worker.fetch_image", fetch)
    monkeypatch.setattr("nutrium.worker.polza", provider)
    assert send(factory, "first-plate", "", photo="plate") == "ok"
    run_food_job(factory, PILOT, "first-plate")
    assert send(factory, "package", "Одна штука весит 44 грамма.", photo="label") == "ok"
    run_food_job(factory, PILOT, "package")
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert "Сколько штук было в порции?" in render(app).plain_text()
        assert not any(action.startswith("ok:") for action in actions(render(app)))
    assert click(factory, "premature-commit", "confirm") == "error"
    assert send(factory, "answer-count", "две штуки") == "ok"
    assert click(factory, "commit-count", "confirm") == "ok"
    with factory() as db:
        entry = db.scalar(select(Entry))
        assert entry.data["amount"] == 88 and round(entry.data["actual"]["kcal"]) == 171


@pytest.mark.parametrize("confirmation", ["Да, верно", "Именно в этих единицах"])
def test_onboarding_confirmed_units_and_routine_merge(factory, monkeypatch, confirmation):
    config = PILOT.model_copy(update={"polza_key": PILOT.polza_key.__class__("model-key")})
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    send(factory, "start-units", "/start", settings=config)
    click(factory, "intro-units", "pilot_continue", settings=config)
    click(factory, "onboard-units", "onboard", settings=config)
    send(factory, "age-units", "мне 20 лет, пол мужской", settings=config)

    def finish_profile(key, extraction):
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "profile", Job.key == key))
            job_id, owner = job.id, job.owner

        def response(request):
            body = json.loads(request.content)
            payload = json.loads(body["messages"][1]["content"][0]["text"])
            assert {"sex", "age_years"} <= set(payload["provided_fields"])
            assert payload["requested"] == ("activity" if key == "full-routine" else "height")
            if key == "pair-clarification":
                assert payload["clarification"]["previous_input"] == "187 75"
                assert "рост" in payload["clarification"]["question"]
            return httpx.Response(
                200, json={"choices": [{"message": {"content": extraction.model_dump_json()}}]}
            )

        def model(settings, category, payload):
            assert category == "profile"
            return polza(settings, category, payload, transport=httpx.MockTransport(response))

        monkeypatch.setattr("nutrium.worker.polza", model)
        asyncio.run(run_job(factory, config, object(), job_id, owner))
        with factory() as db:
            assert db.get(Job, job_id).status == "done"

    send(factory, "bare-pair", "187 75", settings=config)
    finish_profile(
        "bare-pair",
        ProfileExtraction(question="187 — это рост в сантиметрах, а 75 — вес в килограммах?"),
    )
    send(factory, "pair-clarification", confirmation, settings=config)
    if confirmation != "Да, верно":
        finish_profile("pair-clarification", ProfileExtraction(height=187, weight=75))
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire) == (3, 6, "activity")
        assert app.account.questionnaire["height"] == 187
        assert app.account.questionnaire["weight"] == 75
    routine = (
        "В университет 4 раза в неделю и силовые тренировки, их ровно две, по полтора часа. "
        "С понедельника по пятницу хожу пешком по 36 минут. "
        "В остальное время работаю сидя. В среднем 8 200 шагов."
    )
    send(factory, "full-routine", routine, settings=config)
    finish_profile(
        "full-routine",
        ProfileExtraction(
            activity="low",
            training_kind="strength",
            training_sessions=4,
            walking_minutes_week=180,
            daily_steps=9000,
        ),
    )
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert onboarding_step(app, app.account.questionnaire) == (4, 6, "goal")
        assert app.account.questionnaire["training_sessions"] == 2
        assert app.account.questionnaire["daily_steps"] == 8200
        assert app.account.questionnaire["walking_minutes_week"] == 180
    click(factory, "goal-units", "ob:lose", settings=config)
    click(factory, "zone-units", "ob:novosibirsk", settings=config)
    click(factory, "risk-units", "ob:none", settings=config)
    click(factory, "apply-units", "ob:confirm", settings=config)
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.profile.training_minutes == 90
        assert app.profile.strength_sessions == 2
        assert app.target().protein == 165
        assert app.account.questionnaire is None


def test_deterministic_manual_pins_survive_target_suspension(factory):
    enroll(factory)
    click(factory, "settings-pins", "settings")
    click(factory, "form-pins", "form:pins")
    assert send(factory, "enter-pins", "ккал=2200; белки=160; жиры=80") == "ok"
    click(factory, "apply-pins", "confirm")
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert app.target_values(app.target()) == {
            "kcal": 2200,
            "protein": 160,
            "fat": 80,
            "carbs": 210,
        }
        app.measure(app.day_at(NOW), "weight", 55)
        assert app.target() is None and app.target_preferences() == {
            "kcal": 2200,
            "protein": 160,
            "fat": 80,
        }
        app.measure(app.day_at(NOW), "weight", 75)
        regenerated, _ = app.target_plan()
        assert regenerated.carbs == 210 and regenerated.fat == 80


def test_mark_closed_food_day_incomplete_through_history(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        yesterday = app.adjacent(app.day_at(NOW), -1)
        draft = app.new_food([FOOD], day=yesterday.id)
        app.confirm(draft.id, draft.version)
        app.show("diary", day=yesterday.id)
        assert "intake_status:incomplete" in actions(render(app))
        key = yesterday.id
    assert click(factory, "mark-incomplete", "intake_status:incomplete") == "ok"
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert not app.fact(app.resolve_day(key)).eligible
        assert "intake_status:clear" in actions(render(app))
    assert click(factory, "unmark-incomplete", "intake_status:clear") == "ok"
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        assert app.fact(app.resolve_day(key)).eligible


def test_local_routine_distinguishes_weekly_walks_and_training_absence():
    from nutrium.inputs import questionnaire_input

    def parsed(text):
        return questionnaire_input(text, "activity", NOW.date())

    walk = parsed("Работаю сидя. Четыре раза в неделю хожу пешком по 25 минут.")
    assert walk["walking_minutes_week"] == 100
    assert "training_sessions" not in walk
    absence = parsed("Работаю сидя. Тренировок нет.")
    assert absence["training_sessions"] == 0 and absence["strength"] is False
    run = parsed("Работаю сидя. Силовых нет, бегаю 4 раза в неделю по 40 минут.")
    assert run["training_kind"] == "running" and run["strength_sessions"] == 0
    assert run["training_sessions"] == 4 and run["training_minutes"] == 40
    assert run["activity"] == "low"


def test_save_rename_feedback_and_return_to_exact_origin(factory):
    from nutrium.telegram import rich

    enroll(factory)
    with factory.begin() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        yesterday = app.resolve_day("yesterday")
        result = app.record_food(
            [FOOD.change(name="Хлеб пшенично-ржаной", amount=56).snapshot()], day=yesterday
        )
        entry_id = result["ids"][0]
        app.show("entry", id=entry_id, back={"name": "diary", "day": yesterday.id})
        receipt = render(app, {"name": "receipt", "result": result})
        html = rich(receipt).html
        assert "Записано · 24 ноября 2026 года" in html
        assert "<table" not in html and " К" in html and " У" in html

    assert click(factory, "stage-save", "save_meal") == "ok"
    assert click(factory, "save", "confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        saved = render(app)
        assert saved.title == "Блюдо сохранено"
        assert saved.buttons[-1] == [("На главную", "today"), ("Назад", "back")]
        meal_id = db.scalar(select(SavedMeal.id))
    assert click(factory, "restore-entry", "back") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["id"] == entry_id
    assert click(factory, "saved-meal", f"meal:{meal_id}") == "ok"
    assert click(factory, "edit", "edit_meal") == "ok"
    assert send(factory, "rename", "Переименуй в Хлеб") == "ok"
    assert click(factory, "open-feedback", "feedback") == "ok"
    assert send(factory, "feedback", "Тестовая проверка переименования") == "ok"
    assert click(factory, "feedback-send", "feedback_send") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        screen = render(app)
        assert screen.title == "Изменение блюда"
        assert screen.lead == "Хлеб · 56 г"
        assert "Что хотите изменить?" in screen.emphasis
        assert "Отмена" in {label for row in screen.buttons for label, _ in row}
    assert click(factory, "commit", "confirm") == "ok"
    with factory() as db:
        meal = db.get(SavedMeal, meal_id)
        assert meal.data["name"] == "Хлеб" and meal.data["amount"] == 56
        assert not db.scalar(select(Job.id).where(Job.kind == "recognize"))


def test_admin_changes_live_limits_and_disables_them_with_beta_tools(factory):
    from nutrium.storage import effective_limit

    enroll(factory)
    assert send(factory, "admin", "/admin") == "ok"
    assert click(factory, "limit", "limit:food") == "ok"
    assert send(factory, "limit-value", "0") == "ok"
    with factory.begin() as db:
        from nutrium.domain import RuleError

        app = Diary.for_chat(db, PILOT, OWNER, NOW)
        assert effective_limit(db, PILOT, "food_quota") == 0
        assert (
            effective_limit(db, PILOT.model_copy(update={"beta_tools": False}), "food_quota") == 12
        )
        with pytest.raises(RuleError, match="Лимит распознаваний"):
            app.reserve_food("would-exceed")
    assert click(factory, "limit-reset", "limit:food") == "ok"
    assert send(factory, "reset-value", "сбросить") == "ok"
    with factory() as db:
        assert effective_limit(db, PILOT, "food_quota") == 12
    unauthorized = PILOT.model_copy(update={"admin_ids": ""})
    assert send(factory, "denied", "/admin", settings=unauthorized) == "error"
    assert send(factory, "feedback-allowed", "/feedback", settings=unauthorized) == "ok"


@pytest.mark.parametrize("raw", ["Что ты умеешь?", "А что ты можешь?", "Чем ты можешь помочь?"])
def test_nutrium_capability_paraphrases_use_a_standalone_model_reply(factory, monkeypatch, raw):
    config = PILOT.model_copy(update={"polza_key": SecretStr("fixture")})
    enroll(factory, config)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)

    def model(settings, category, payload, images):
        assert payload["text"] == raw
        return Outcome(
            FoodRecognition(
                candidates=[
                    FoodCandidate(
                        kind="reply", answer="Я помогаю вести дневник питания по фото и тексту."
                    )
                ]
            ),
            {"category": category, "result": "ok"},
        )

    monkeypatch.setattr("nutrium.worker.polza", model)
    assert send(factory, "request", raw, settings=config) == "ok"
    run_food_job(factory, config, "request")
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.presentation.screen["name"] == "today"
        assert not app.open_drafts()
        job = db.scalar(select(Job).where(Job.key.startswith("model_reply:")))
        assert "дневник питания" in job.data["background"]["text"]
        reservation_key = job.data["reservation"]
        assert app.record("quota", reservation_key).data["state"] == "reserved"
        job_id, owner = job.id, job.owner

    sent = []

    class Chat:
        async def send_message(self, **kwargs):
            from types import SimpleNamespace

            assert "дневник питания" in kwargs["text"]
            assert kwargs["reply_markup"] is None
            sent.append(kwargs["text"])
            return SimpleNamespace(message_id=321)

    asyncio.run(run_job(factory, config, Chat(), job_id, owner))
    asyncio.run(run_job(factory, config, Chat(), job_id, owner))
    assert len(sent) == 1
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.record("quota", reservation_key).data["state"] == "charged"
        assert len(db.scalars(app.records("quota")).all()) == 1
        assert db.get(Job, job_id).status == "done"
        assert not app.entries(app.day_at(NOW))


def test_information_job_uses_one_model_call_and_cannot_create_food_record(factory, monkeypatch):
    config = PILOT.model_copy(update={"polza_key": SecretStr("fixture")})
    enroll(factory, config)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    calls = []

    def model(settings, category, payload, images):
        calls.append(payload)
        candidate = FoodCandidate(kind="information", foods=[FOOD.change(name="Гречка")])
        return Outcome(
            FoodRecognition(candidates=[candidate]), {"category": category, "result": "ok"}
        )

    monkeypatch.setattr("nutrium.worker.polza", model)
    assert send(factory, "query", "Сколько калорий в 100 г гречки?", settings=config) == "ok"
    run_food_job(factory, config, "query")
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.presentation.screen["name"] == "draft"
        assert "Гречка" in render(app).plain_text()
        assert len(app.open_drafts()) == 1 and not app.entries(app.day_at(NOW))
    assert len(calls) == 1 and calls[0]["entry_mode"] == "food"


def test_training_type_uses_specific_discipline_across_clauses():
    from nutrium.inputs import questionnaire_input

    raw = "Дважды в неделю тренируюсь в зале по часу. Там делаю силовые упражнения."
    data = questionnaire_input(raw, "activity", NOW.date())
    assert data["training_kind"] == "strength" and data["strength"]
    assert (
        questionnaire_input(raw + " Ещё плаваю.", "activity", NOW.date())["training_kind"]
        == "mixed"
    )
