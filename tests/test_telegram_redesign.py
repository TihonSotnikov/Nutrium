import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import SendRichMessage
from test_workflows import FOOD, NOW, OWNER, PILOT, PROFILE, enroll

from nutrium.analytics import history_series
from nutrium.presentation import TelegramDiary
from nutrium.screens import Screen, render
from nutrium.telegram import deliver, rich


def test_home_shows_direct_navigation_and_ratio_bars(factory):
    enroll(factory)
    with factory.begin() as db:
        diary = TelegramDiary.open(db, PILOT, OWNER, NOW)
        screen = render(diary, {"name": "today"})
        actions = {key for row in screen.buttons for _, key in row}
        assert {
            "diary",
            "meals",
            "stats",
            "settings",
            "form:weight",
            "feedback",
        } == actions
        assert screen.bar == "▱" * 9
        markup = rich(screen).html
        assert "<h3>Сегодня · 25 ноября<br>&#160;</h3>" in markup
        assert "ккал <code>" in markup
        assert "<table compact>" in markup
        assert '<td align="center">Белки' in markup
        assert markup.count("<code>") == 4
        assert "Белки" in screen.plain_text()

        diary.measure(diary.day_at(NOW), "weight", 75)
        result = render(diary, {"name": "today"})
        assert not any(action == "form:weight" for row in result.buttons for _, action in row)


def test_neutral_diary_hides_nutrition_and_weight(factory):
    enroll(factory)
    with factory.begin() as db:
        settings = PILOT.model_copy(update={"beta_tools": False})
        diary = TelegramDiary.open(db, settings, OWNER, NOW)
        diary.confirm_profile(PROFILE.model_copy(update={"risk": "eating_disorder"}))
        draft = diary.new_food([FOOD])
        preview = render(diary, {"name": "draft", "id": draft.id})
        assert "Яблоко · 100 г" in preview.plain_text()
        assert "ккал" not in preview.plain_text()
        home = render(diary, {"name": "today"})
        assert not home.macros and not home.value
        assert not any(
            action in ("form:weight", "stats", "feedback")
            for row in home.buttons
            for _, action in row
        )


def test_chart_series_keeps_gaps_and_historical_targets(factory):
    enroll(factory)
    with factory.begin() as db:
        diary = TelegramDiary.open(db, PILOT, OWNER, NOW)
        day = diary.day_at(NOW)
        draft = diary.new_food([FOOD], day=day.id)
        diary.confirm(draft.id, draft.version)
        expected = diary.target_values(diary.target())
    with factory.begin() as db:
        diary = TelegramDiary.open(db, PILOT, OWNER, NOW + timedelta(days=1))
        yesterday, today = history_series(diary, period=2)
        assert yesterday.day == day.id
        assert yesterday.closed and not today.closed
        assert yesterday.actual["kcal"] == 52
        assert yesterday.target == expected
        assert today.actual["kcal"] is None
        assert today.completeness == "missing"


def test_rich_fallback_preserves_text_actions_and_private_delivery():
    class Bot:
        async def send_rich_message(self, **kwargs):
            raise TelegramBadRequest(SendRichMessage(**kwargs), "Unsupported method")

        async def send_message(self, **kwargs):
            assert kwargs["chat_id"] == OWNER
            assert kwargs["text"] == "Сегодня\n\n1 200 ккал\nБелки · 75 г"
            assert kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "3~settings"
            assert kwargs["protect_content"]
            return SimpleNamespace(message_id=9)

    screen = Screen(
        title="Сегодня",
        value="1 200 ккал",
        macros=[("Белки", "75 г", None)],
        buttons=[[("Настройки", "settings")]],
    )
    assert asyncio.run(deliver(Bot(), OWNER, None, 3, screen)) == 9


def test_uncertain_rich_send_is_not_duplicated_by_fallback():
    class Bot:
        async def send_rich_message(self, **kwargs):
            raise TelegramNetworkError(SendRichMessage(**kwargs), "Lost response")

        async def send_message(self, **kwargs):
            pytest.fail("An unacknowledged send must stay uncertain.")

    with pytest.raises(TelegramNetworkError):
        asyncio.run(deliver(Bot(), OWNER, None, 3, Screen("Nutrium")))


def test_relative_dates_and_calendar_grammar():
    from datetime import date

    from nutrium.screens import date_caption

    today = date(2026, 1, 1)
    assert [date_caption((today + timedelta(days=k)).isoformat(), today) for k in range(-2, 3)] == [
        "Позавчера",
        "Вчера",
        "Сегодня",
        "Завтра",
        "Послезавтра",
    ]
    assert date_caption("2026-12-04", today) == "4 декабря, пятница"
    assert date_caption("2025-05-11", today) == "11 мая 2025 года, воскресенье"


def test_multimetric_charts_use_both_themes_and_period_in_title(factory):
    from io import BytesIO

    from PIL import Image

    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        draft = app.new_food([FOOD])
        app.confirm(draft.id, draft.version)
        state = {
            "name": "chart",
            "metric": "kcal",
            "period": 30,
            "metrics": ["kcal", "protein", "fat", "carbs"],
        }
        dark = render(app, state)
        assert dark.title == "Калории, белки, жиры и углеводы · 30 дней"
        assert "Калории слева, граммы справа" in dark.text
        assert (
            sum(
                label.startswith("✓") and action.startswith("chart_toggle:")
                for row in dark.buttons
                for label, action in row
            )
            == 4
        )
        app.account.settings = {**app.account.settings, "dark_charts": False}
        light = render(app, state)
        assert Image.open(BytesIO(light.image)).getpixel((0, 0))[:3] == (251, 252, 255)
        assert Image.open(BytesIO(dark.image)).getpixel((0, 0))[:3] == (17, 27, 45)
