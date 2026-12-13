import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
import zxingcpp
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import DeleteMessage, SendMessage
from PIL import Image, ImageDraw, ImageFont
from pydantic import SecretStr
from sqlalchemy import select
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.controller import handle_event
from nutrium.integrations import Outcome, polza, product_lookup
from nutrium.presentation import TelegramDiary
from nutrium.recognition import FoodCandidate, FoodRecognition, Label
from nutrium.storage import Draft, Entry, ModelCost, SavedMeal
from nutrium.worker import candidate, run_job

EAN = "4670025410090"
WHEY = Label(name="Сывороточный протеин", energy=430, protein=80, fat=9, carbs=7, serving_mass=30)


class Chat:
    """Models message-id order and removal, independently of Nutrium's session state."""

    def __init__(self):
        self.messages = {}
        self.last = 100
        self.protected_history = set()
        self.files = {}
        self.feedback_attempts = 0
        self.feedback_rate_limited = False
        self.reject_feedback = False
        self.lose_feedback_response = False

    def append(self, text, markup=None):
        self.last += 1
        self.messages[self.last] = (text, markup)
        return SimpleNamespace(message_id=self.last)

    @property
    def active(self):
        (message_id,) = (key for key, (_, markup) in self.messages.items() if markup)
        assert message_id == max(self.messages)
        return message_id

    def button(self, action):
        markup = self.messages[self.active][1]
        (callback,) = (
            button.callback_data
            for row in markup.inline_keyboard
            for button in row
            if button.callback_data.split("~", 1)[1] == action
        )
        return callback

    async def edit_message_reply_markup(self, *, chat_id, message_id):
        if message_id in self.messages:
            text, _ = self.messages[message_id]
            self.messages[message_id] = (text, None)

    async def delete_message(self, chat_id, message_id):
        if message_id in self.protected_history:
            raise TelegramBadRequest(
                DeleteMessage(chat_id=chat_id, message_id=message_id), "Message can't be deleted"
            )
        self.messages.pop(message_id, None)

    async def send_rich_message(self, *, rich_message, reply_markup, **kwargs):
        return self.append(rich_message.html, reply_markup)

    async def edit_message_text(self, *, message_id, rich_message, reply_markup, **kwargs):
        assert message_id == max(self.messages)
        self.messages[message_id] = (rich_message.html, reply_markup)

    async def send_message(self, *, text, reply_markup, chat_id, **kwargs):
        if text == "Отзыв отправлен.":
            self.feedback_attempts += 1
            method = SendMessage(chat_id=chat_id, text=text)
            if self.feedback_rate_limited and self.feedback_attempts == 1:
                raise TelegramRetryAfter(method, "retry", 1)
            if self.reject_feedback:
                raise TelegramBadRequest(
                    method, "can't parse entities with a private fixture message"
                )
            if self.lose_feedback_response:
                self.append(text, reply_markup)
                raise TimeoutError
        return self.append(text, reply_markup)

    async def send_chat_action(self, **kwargs):
        pass

    async def download(self, file_id, *, destination, timeout):
        destination.write(self.files[file_id])


@pytest.fixture
def chat_flow(factory, monkeypatch):
    clock = [NOW]
    monkeypatch.setattr("nutrium.worker.now", lambda: clock[0])
    chat = Chat()
    return chat, clock


def drain(factory, config, chat, *, delivery=True):
    async def drain_jobs():
        for _ in range(40):
            pair = candidate(factory, delivery=delivery)
            if pair is None:
                return
            await run_job(factory, config, chat, *pair)
        pytest.fail("Queue did not settle")

    asyncio.run(drain_jobs())


def tap(factory, config, chat, now, key, action):
    return handle_event(
        factory,
        config,
        OWNER,
        key,
        now,
        callback_data=chat.button(action),
        message_id=chat.active,
        bot_message=True,
    )


def message(factory, config, chat, now, key, text="", *, photo=None, voice=None):
    source = chat.append(text or "Приложение").message_id
    status = handle_event(
        factory,
        config,
        OWNER,
        key,
        now,
        raw=text,
        photo=photo,
        voice=voice,
        source_ids=(source,),
    )
    return status, source


def test_one_tap_saved_dish_receipts_weight_settings_and_cleanup(factory, chat_flow):
    chat, clock = chat_flow
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        app.apply_meal(
            {
                "items": [FOOD.change(name="Полутвёрдый сыр", amount=57).snapshot()],
                "name": "Полутвёрдый сыр",
            }
        )
        meal_id = db.scalar(select(SavedMeal.id))
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, clock[0], "meals", "meals") == "ok"
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, clock[0], "cheese", f"meal:{meal_id}") == "ok"
    drain(factory, PILOT, chat)
    old = chat.active
    chat.protected_history.add(old)
    assert "<p>Полутвёрдый сыр · 57 г</p><h1>30 ккал</h1>" in chat.messages[old][0]
    assert "Углеводы<br>" in chat.messages[old][0] and "7,9&#160;г</td>" in chat.messages[old][0]
    assert "Обычная порция" not in chat.messages[old][0]
    markup = chat.messages[old][1]
    assert any(button.text == "Записать" for row in markup.inline_keyboard for button in row)
    action = chat.button("use_meal")

    def repeat(key):
        return handle_event(
            factory,
            PILOT,
            OWNER,
            key,
            NOW,
            callback_data=action,
            message_id=old,
            bot_message=True,
        )

    if factory.kw["bind"].dialect.name == "postgresql":
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(repeat, ("record-a", "record-b")))
    else:
        outcomes = [repeat("record-a"), repeat("record-b")]
    assert sorted(outcomes) == ["ok", "stale"]
    drain(factory, PILOT, chat)
    assert chat.messages[old][1] is None
    assert any(
        "Записано" in content and "57 г" in content
        for content, kb in chat.messages.values()
        if not kb
    )
    with factory() as db:
        (entry,) = db.scalars(select(Entry)).all()
        assert entry.data["amount"] == 57
        assert db.get(SavedMeal, meal_id).uses == 1
        assert not db.scalar(select(Draft))
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.presentation.screen["name"] == "today"
        assert db.scalars(select(SavedMeal.id)).all() == [meal_id]
    assert "Сегодня" in chat.messages[chat.active][0]
    assert tap(factory, PILOT, chat, NOW, "weight", "form:weight") == "ok"
    drain(factory, PILOT, chat)
    result, source = message(factory, PILOT, chat, NOW, "weigh-in", "75,3 кг")
    assert result == "ok"
    drain(factory, PILOT, chat)
    assert source not in chat.messages
    assert any(
        "Записано" in content and "75,3" in content
        for content, kb in chat.messages.values()
        if not kb
    )
    assert tap(factory, PILOT, chat, NOW, "settings", "settings") == "ok"
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, NOW, "day-boundary", "form:day_start") == "ok"
    drain(factory, PILOT, chat)
    result, source = message(factory, PILOT, chat, NOW, "boundary", "05:30")
    assert result == "ok"
    drain(factory, PILOT, chat)
    assert source not in chat.messages
    assert chat.active > old


@pytest.mark.parametrize("outcome", ["retry", "rejected", "uncertain"])
def test_feedback_receipt_during_onboarding_keeps_latest_screen(factory, chat_flow, outcome):
    chat, clock = chat_flow
    chat.feedback_rate_limited = outcome == "retry"
    chat.reject_feedback = outcome == "rejected"
    chat.lose_feedback_response = outcome == "uncertain"
    assert message(factory, PILOT, chat, NOW, "start", "/start")[0] == "ok"
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, NOW, "continue", "pilot_continue") == "ok"
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, NOW, "survey", "onboard") == "ok"
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, NOW, "feedback-menu", "feedback") == "ok"
    drain(factory, PILOT, chat)
    _, first = message(
        factory,
        PILOT,
        chat,
        NOW,
        "feedback-text",
        "Не получилось открыть экран",
    )
    drain(factory, PILOT, chat)
    _, second = message(factory, PILOT, chat, NOW, "feedback-photo", photo=["a", "b"])
    drain(factory, PILOT, chat)
    assert tap(factory, PILOT, chat, NOW, "feedback-send", "feedback_send") == "ok"
    drain(factory, PILOT, chat)
    if outcome == "retry":
        assert chat.feedback_attempts == 1
        assert message(factory, PILOT, chat, NOW, "age", "Мне 30 лет, пол мужской")[0] == "ok"
        drain(factory, PILOT, chat)
        clock[0] += timedelta(seconds=2)
        drain(factory, PILOT, chat)
        assert chat.feedback_attempts == 2
        assert "Рост и вес" in chat.messages[chat.active][0]
        assert any(text == "Отзыв отправлен." and not kb for text, kb in chat.messages.values())
    else:
        assert "Отзыв сохранён." in chat.messages[chat.active][0]
        assert chat.feedback_attempts == 1
    with factory() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, clock[0])
        assert app.presentation.screen["name"] == "onboard"
        feedback = db.scalar(app.records("feedback"))
        assert feedback.data["text"] == "Не получилось открыть экран"
        assert feedback.data["photos"] == ["a", "b"]
        assert {"feedback-menu", "feedback-text", "feedback-photo"} <= {
            row["operation"] for row in feedback.data["context"]["actions"]
        }
        diagnostics = [row.data for row in db.scalars(app.records("diagnostic"))]
        failure = next(
            item
            for item in diagnostics
            if item["type"] == "delivery"
            and item["screen"] == "feedback_ack"
            and item["result"] != "delivered"
        )
        assert failure["method"] == (None if outcome == "uncertain" else "sendMessage")
        assert failure["screen"] == "feedback_ack"
        assert failure["feedback"] == feedback.id
        assert "private fixture" not in json.dumps(failure)
    assert first not in chat.messages and second not in chat.messages


def whey_photo(*, barcode=False):
    canvas = Image.new("RGB", (720, 540), "white")
    table = (
        "Nutrition facts        per 100 g      per 30 g",
        "Energy, kcal             430            129",
        "Protein, g                80             24",
        "Fat, g                     9            2.7",
        "Carbohydrates, g           7            2.1",
    )
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=22)
    for i, row in enumerate(table):
        draw.text((15, 80 + i * 44), row, fill="black", font=font)
    if barcode:
        canvas.paste(
            Image.fromarray(
                zxingcpp.write_barcode_to_image(
                    zxingcpp.create_barcode(EAN, zxingcpp.BarcodeFormat.EAN13), scale=3
                )
            ),
            (10, 350),
        )
        canvas.paste(
            Image.fromarray(
                zxingcpp.write_barcode_to_image(
                    zxingcpp.create_barcode(
                        "https://example.test/whey", zxingcpp.BarcodeFormat.QRCode
                    ),
                    scale=2,
                )
            ),
            (550, 40),
        )
    with BytesIO() as jpeg:
        canvas.save(jpeg, "JPEG")
        return jpeg.getvalue()


@pytest.mark.parametrize("outcome", ["disabled", "missing", "unavailable", "invalid", "incomplete"])
def test_catalog_fallback_reads_uncaptioned_whey_in_same_draft(
    factory, chat_flow, monkeypatch, outcome
):
    chat, _ = chat_flow
    config = PILOT.model_copy(
        update={"catalog_enabled": outcome != "disabled", "polza_key": SecretStr("fixture")}
    )
    enroll(factory, config)
    chat.files.update(
        {
            "package": whey_photo(barcode=True),
            "label": whey_photo(barcode=True),
            "label-side": whey_photo(),
            "bad": b"not an image",
            "voice": b"OggSfixture",
        }
    )
    calls = []

    def catalog(config, code):
        assert code == EAN
        calls.append(code)
        return (
            (WHEY.model_copy(update={"fat": None}), outcome)
            if outcome == "incomplete"
            else (None, outcome)
        )

    def response(request):
        body = json.loads(request.content)
        assert (
            "Read the nutrition label for the existing food draft" in body["messages"][0]["content"]
        )
        input_content = body["messages"][1]["content"]
        payload = json.loads(input_content[0]["text"])
        assert (
            payload["label_photo"] is True
            and payload["text"] == ""
            and payload["previous_images"] == 0
        )
        assert len(input_content) in (2, 3)
        # The fixture uses the archived label's stable basis. The 30 g column is 129/24/2.7/2.1.
        value = FoodRecognition(candidates=[FoodCandidate(kind="label", label=WHEY)])
        return httpx.Response(
            200, json={"choices": [{"message": {"content": value.model_dump_json()}}]}
        )

    def model(settings, category, payload, images):
        return polza(settings, category, payload, images, transport=httpx.MockTransport(response))

    monkeypatch.setattr("nutrium.worker.product_lookup", catalog)
    monkeypatch.setattr("nutrium.worker.polza", model)
    monkeypatch.setattr(
        "nutrium.worker.transcribe",
        lambda config, data: Outcome("45 граммов", {"result": "ok", "category": "voice"}),
    )
    drain(factory, config, chat)
    assert message(factory, config, chat, NOW, "package", photo="package")[0] == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    assert EAN in chat.messages[chat.active][0]
    assert "Пришлите фото таблицы" in chat.messages[chat.active][0]
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        draft_id = app.presentation.screen["id"]
        assert not db.scalar(select(ModelCost))
    assert message(factory, config, chat, NOW, "unreadable", photo="bad")[0] == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    assert "Не удалось прочитать этикетку" in chat.messages[chat.active][0]
    assert message(factory, config, chat, NOW, "album", photo=["label", "label-side"])[0] == "ok"
    assert (
        message(factory, config, chat, NOW, "repeat-album", photo=["label", "label-side"])[0]
        == "ok"
    )
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert app.presentation.screen["id"] == draft_id
        assert db.get(Draft, draft_id).data["pending"]["nutrition"] == WHEY.pending()["nutrition"]
        assert db.scalar(select(ModelCost)).data["category"] == "food"
    assert message(factory, config, chat, NOW, "grams", "30 г")[0] == "ok"
    drain(factory, config, chat)
    assert "129 ккал" in chat.messages[chat.active][0]
    assert (
        message(
            factory, config, chat, NOW, "voice", voice={"file": "voice", "duration": 3, "size": 11}
        )[0]
        == "ok"
    )
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        draft = db.get(Draft, draft_id)
        assert draft.data["items"][0]["amount"] == 45
        assert draft.data["items"][0]["actual"]["kcal"] == 193.5
        assert len(db.scalars(select(ModelCost)).all()) == 2
        assert len(db.scalars(app.records("quota")).all()) == 1
    assert calls == [EAN]
    with factory() as db:
        draft_version = db.get(Draft, draft_id).version
    assert tap(factory, config, chat, NOW, "confirm-whey", f"ok:{draft_version}") == "ok"
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert db.scalar(app.records("quota")).data["state"] == "charged"
        assert db.scalar(select(Entry)).data["amount"] == 45


@pytest.mark.parametrize(
    ("code", "body", "status"),
    [
        (404, {}, "missing"),
        (200, {"status": 0, "status_verbose": "product not found"}, "missing"),
        (429, {}, "unavailable"),
        (503, {}, "unavailable"),
        (200, {"status": 1, "product": []}, "invalid"),
        (200, {"status": 1, "product": {"nutriments": {"fat_100g": -2}}}, "invalid"),
        (200, {"status": 1, "product": {"nutriments": {}}}, "incomplete"),
    ],
)
def test_catalog_response_classes(code, body, status):
    config = PILOT.model_copy(update={"catalog_enabled": True})
    assert product_lookup(
        config, EAN, transport=httpx.MockTransport(lambda _: httpx.Response(code, json=body))
    ) == (None, status)


@pytest.mark.parametrize("cancel", [False, True])
def test_different_photo_supersedes_inflight_model_and_preserves_quota(
    factory, chat_flow, monkeypatch, cancel
):
    chat, _ = chat_flow
    config = PILOT.model_copy(update={"polza_key": SecretStr("fixture"), "food_quota": 1})
    enroll(factory, config)
    chat.files.update({name: whey_photo() for name in ("old", "replacement", "unreadable")})
    ready, release = Event(), Event()
    calls = []

    def model(config, category, payload, images):
        calls.append(payload)
        if len(calls) == 1:
            ready.set()
            assert release.wait(timeout=5)
            label = WHEY.model_copy(update={"energy": 999})
        elif len(calls) == 2:
            label = WHEY
        else:
            return Outcome(None, {"result": "invalid", "category": "food"})
        value = FoodRecognition(candidates=[FoodCandidate(kind="label", label=label)])
        return Outcome(value, {"result": "ok", "category": "food"})

    monkeypatch.setattr("nutrium.worker.polza", model)
    drain(factory, config, chat)
    assert message(factory, config, chat, NOW, "barcode-input", EAN)[0] == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    assert message(factory, config, chat, NOW, "old-photo", photo="old")[0] == "ok"
    drain(factory, config, chat)

    async def replace_while_running():
        key, owner = candidate(factory, delivery=False)
        first = asyncio.create_task(run_job(factory, config, chat, key, owner))
        try:
            assert await asyncio.to_thread(ready.wait, 2)
            assert message(factory, config, chat, NOW, "new-photo", photo="replacement")[0] == "ok"
            if cancel:
                assert (
                    message(factory, config, chat, NOW, "cancel", "Отмени удали отмена")[0] == "ok"
                )
        finally:
            release.set()
            await first

    asyncio.run(replace_while_running())
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        if cancel:
            assert not app.open_drafts()
            assert app.presentation.screen["name"] == "today"
            assert db.scalar(app.records("quota")).data["state"] == "released"
        else:
            (draft,) = app.open_drafts()
            assert draft.data["pending"]["nutrition"]["kcal"] == 430
            assert db.scalar(app.records("quota")).data["state"] == "reserved"
    assert len(calls) == (1 if cancel else 2)
    if cancel:
        return
    assert message(factory, config, chat, NOW, "portion", "30 г")[0] == "ok"
    drain(factory, config, chat)
    assert message(factory, config, chat, NOW, "invalid-retake", photo="unreadable")[0] == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        (draft,) = app.open_drafts()
        assert draft.data["items"][0]["actual"]["kcal"] == 129
        assert len(db.scalars(app.records("quota")).all()) == 1
        assert db.scalar(app.records("quota")).data["state"] == "reserved"
        assert len(db.scalars(select(ModelCost)).all()) == 3


def test_catalog_selects_one_complete_basis_even_when_preferred_column_is_partial():
    config = PILOT.model_copy(update={"catalog_enabled": True})
    body = {
        "status": 1,
        "product": {
            "name": "fixture",
            "nutrition_data_per": "serving",
            "serving_quantity": 30,
            "serving_quantity_unit": "g",
            "nutriments": {
                "energy-kcal_serving": 129,
                "proteins_serving": 24,
                "energy-kcal_100g": 430,
                "proteins_100g": 80,
                "fat_100g": 9,
                "carbohydrates_100g": 7,
            },
        },
    }

    def get(_):
        return httpx.Response(200, json=body)

    label, status = product_lookup(config, EAN, transport=httpx.MockTransport(get))
    assert status == "found"
    assert label.basis_amount == 100 and label.basis_unit == "g"
    assert label.pending()["nutrition"] == WHEY.pending()["nutrition"]
    body["product"]["nutriments"].update({"fat_serving": 2.7, "carbohydrates_serving": 2.1})
    label, status = product_lookup(config, EAN, transport=httpx.MockTransport(get))
    assert status == "found"
    assert label.basis_unit == "serving" and label.serving_mass == 30
    assert label.pending()["nutrition"] == {"kcal": 129, "protein": 24, "fat": 2.7, "carbs": 2.1}


def test_canceling_one_food_preview_does_not_release_shared_reservation(factory):
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        app.reserve_food("one-attempt")
        first = app.new_food([FOOD], reservation="one-attempt")
        second = app.new_food([FOOD], day="yesterday", reservation="one-attempt")
        app.cancel(first)
        assert app.record("quota", "one-attempt").data["state"] == "reserved"
        app.confirm(second.id, second.version)
        assert app.record("quota", "one-attempt").data["state"] == "charged"


@pytest.mark.parametrize("catalog_enabled", [False, True], ids=["manual-fallback", "catalog-found"])
def test_barcode_entry_works_without_spending_model_quota(
    factory, chat_flow, monkeypatch, catalog_enabled
):
    chat, _ = chat_flow
    config = PILOT.model_copy(
        update={"polza_key": SecretStr(""), "catalog_enabled": catalog_enabled}
    )
    enroll(factory, config)
    chat.files["barcode"] = whey_photo(barcode=True)

    def catalog(config, code):
        def response(request):
            assert request.url.path.endswith(f"/{EAN}.json")
            return httpx.Response(
                200,
                json={
                    "status": 1,
                    "product": {
                        "product_name_ru": WHEY.name,
                        "nutrition_data_per": "100g",
                        "serving_quantity": 30,
                        "serving_quantity_unit": "g",
                        "nutriments": {
                            "energy-kcal_100g": 430,
                            "proteins_100g": 80,
                            "fat_100g": 9,
                            "carbohydrates_100g": 7,
                        },
                    },
                },
            )

        return product_lookup(config, code, transport=httpx.MockTransport(response))

    monkeypatch.setattr("nutrium.worker.product_lookup", catalog)
    drain(factory, config, chat)
    assert message(factory, config, chat, NOW, "barcode", photo="barcode")[0] == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    prompt = chat.messages[chat.active][0]
    if catalog_enabled:
        assert "Укажите, сколько вы съели" in prompt
        answer = "30 г"
    else:
        assert "поиск по каталогу отключён" in prompt
        answer = "Сывороточный протеин 30 г, на 100 г 430 ккал, белки 80, жиры 9, углеводы 7"
    assert message(factory, config, chat, NOW, "portion", answer)[0] == "ok"
    drain(factory, config, chat)
    assert "129 ккал" in chat.messages[chat.active][0]
    with factory() as db:
        draft = db.scalar(select(Draft).where(Draft.state == "open"))
        confirm = f"ok:{draft.version}"
    assert tap(factory, config, chat, NOW, "confirm", confirm) == "ok"
    drain(factory, config, chat)
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert db.scalar(select(Entry)).data["actual"]["kcal"] == 129
        assert not db.scalar(app.records("quota"))
        assert not db.scalar(select(ModelCost))


@pytest.mark.parametrize("cancel", [False, True])
def test_dry_buckwheat_processing_message_is_removed(factory, chat_flow, monkeypatch, cancel):
    chat, _ = chat_flow
    config = PILOT.model_copy(update={"polza_key": SecretStr("fixture")})
    enroll(factory, config)
    calls = []

    def model(settings, category, payload, images):
        calls.append(payload["text"])
        buckwheat = FOOD.change(name="Гречневая крупа сухая", amount=100)
        return Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[buckwheat])]),
            {"category": category, "result": "ok"},
        )

    monkeypatch.setattr("nutrium.worker.polza", model)
    raw = "Гречка, сухая, 100 грамм"
    assert message(factory, config, chat, NOW, "buckwheat", raw)[0] == "ok"
    drain(factory, config, chat)
    processing_id = chat.active
    assert "Обрабатываю сообщение…" in chat.messages[processing_id][0]
    if cancel:
        assert tap(factory, config, chat, NOW, "cancel", "cancel") == "ok"
    drain(factory, config, chat, delivery=False)
    drain(factory, config, chat)
    assert processing_id not in chat.messages
    assert calls == ([] if cancel else [raw])
    assert ("Сегодня" if cancel else "Гречневая крупа сухая · 100 г") in chat.messages[chat.active][
        0
    ]
    with factory() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        assert not app.entries(app.day_at(NOW))
