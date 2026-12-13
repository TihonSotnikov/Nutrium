from pathlib import Path
from re import findall

import pytest
from pydantic import SecretStr
from test_workflows import NOW, OWNER, PILOT, enroll

from nutrium.presentation import TelegramDiary
from nutrium.screens import Screen, render
from nutrium.telegram import keyboard, rich
from validation.telegram_payloads import cases, progress_cases

VOICE_PILOT = PILOT.model_copy(update={"polza_key": SecretStr("offline-fixture")})


def test_introductory_payloads(factory):
    with factory.begin() as db:
        app = TelegramDiary.synthetic_account(db, VOICE_PILOT, OWNER, NOW)
        welcome = render(app, {"name": "start"})
        notice = render(app, {"name": "pilot_intro"})
        how = render(app, {"name": "how"})

    html = rich(welcome, 3).html
    assert html.startswith("<h3>Nutrium</h3><h4>Индивидуальный подход")
    assert "<img " not in html and "Просто отправьте, что съели" in html
    assert "бот сам распознает продукты" in html
    assert html.endswith("Условия использования и конфиденциальность</tg-button></p>")
    assert rich(welcome).media is None
    assert [b.callback_data for row in keyboard(welcome, 3).inline_keyboard for b in row] == [
        "3~onboard",
        "3~how",
        "3~feedback",
        "3~legal",
    ]
    html = rich(notice).html
    assert "чтобы понять, что привело к ошибке" in html
    assert "время и тип действия, смену экрана" in html
    assert (
        "Недавняя история действий и сведения об экране приложатся к отзыву автоматически" in html
    )
    assert "записи дневника в эту историю не входят" in html
    assert "только разработчик" not in html

    html = rich(how).html
    parts = [
        "Запись еды",
        "Начальный расчёт",
        "Адаптация под вас",
        "Стартовый расход и активность",
        "Снижение и набор веса",
        "Белки",
        "Жиры и углеводы",
        "Оценка расхода по дневнику",
    ]
    headings = findall(r"<(?:h[34]|b)>([^<]+)</(?:h[34]|b)>", html)
    assert headings == ["Подробнее о Nutrium", *parts]
    assert "<details><summary>Научная основа</summary>" in html
    assert "Дневная цель зависит от того" in html
    assert "Когда накопится достаточно данных" in html
    assert "взвешивайтесь регулярно в похожих условиях" in html
    assert "голосовое сообщение" in html
    links = findall(r'href="([^"]+)"', html)
    methodology = (Path(__file__).resolve().parents[1] / "docs/methodology.md").read_text()
    assert len(links) == len(set(links)) == 8
    assert all(url.startswith("https://") and f"]({url})" in methodology for url in links)
    assert len(how.plain_text().encode("utf-16-le")) // 2 < 4096


@pytest.mark.parametrize(
    "screen, plain, html",
    [
        (
            Screen(title="Заголовок", text="Текст"),
            "Заголовок\nТекст",
            "<p><b>Заголовок</b><br>Текст</p>",
        ),
        (
            Screen(text="Первая строка\n\nВторая строка"),
            "Первая строка\nВторая строка",
            "<p>Первая строка<br>Вторая строка</p>",
        ),
        (
            Screen(emphasis="Когда?", hint="Например, завтра."),
            "Когда?\nНапример, завтра.",
            "<p><b>Когда?</b><br><i>Например, завтра.</i></p>",
        ),
        (
            Screen(title="Заголовок", text="Вопрос?", hint="Например, завтра."),
            "Заголовок\n\nВопрос?\n\nНапример, завтра.",
            "<h3>Заголовок</h3><p>Вопрос?</p><p><i>Например, завтра.</i></p>",
        ),
    ],
)
def test_semantic_spacing(screen, plain, html):
    assert screen.plain_text() == plain
    assert rich(screen).html == html


def test_examples_and_hints_keep_italics_in_standard_transport():
    from nutrium.telegram import standard_text

    screen = Screen(
        text="Уточните массу.\n\nНапример, 150 г.\n\nЗатем подтвердите запись.",
        hint="Чтобы изменить запись, напишите прямо в чат.",
    )
    text, formatting = standard_text(screen)
    assert formatting == {"parse_mode": "HTML"}
    assert "<i>Например, 150 г.</i>\n\nЗатем подтвердите запись." in text
    assert text.endswith("<i>Чтобы изменить запись, напишите прямо в чат.</i>")
    assert "<i>Например, 150 г.</i>" in rich(screen).html


def test_progress_payloads_distinguish_completion_and_keep_alignment(factory):
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, VOICE_PILOT, OWNER, NOW)
        empty = render(app, {"name": "today"})
        variants = dict(progress_cases(app))
    for screen in [empty, *variants.values()]:
        html = rich(screen).html
        assert "ккал <code>" in html
        assert "<table compact>" in html and "bordered" not in html
        assert html.count("<code>") == 4 and html.count("<tr>") == 1
        assert len(screen.bar) == 9
        assert all(len(bar) == 7 for _, _, bar in screen.macros)
        assert [label for label, _, _ in screen.macros] == ["Белки", "Жиры", "Углеводы"]
    assert variants["today-near"].bar == "▰" * 8 + "▱"
    assert variants["today-exact"].bar == variants["today-over"].bar == "▰" * 9
    assert "9 876/" in rich(variants["today-large"]).html
    assert "голосовое сообщение" in rich(empty).html


def test_rendered_interface_keeps_food_flows_and_drops_removed_features(factory):
    with factory.begin() as db:
        app = TelegramDiary.synthetic_account(db, VOICE_PILOT, OWNER, NOW)
        screens = dict(cases(app))
    for screen in screens.values():
        html = rich(screen).html.lower()
        labels = " ".join(label.lower() for row in screen.buttons for label, _ in row)
        for removed in ("вид шкал", "задайте любой вопрос", "обычная порция", "кбжу", "бжу"):
            assert removed not in html and removed not in labels
        assert not any(
            action.split(":")[0] in {"bar_style", "progress_style", "question", "conversation"}
            for row in screen.buttons
            for _, action in row
        )

    html = rich(screens["food-preview"]).html
    assert "Сырники &amp; йогурт · 160 г</p><h1>" in html
    assert "Углеводы<br>" in html and "17,6&#160;г</td>" in html
    assert "</table><p><i>Вес оценён по фото" in html
    assert "приблизительно.</i></p><p><i>Чтобы уточнить" in html
    fallback = screens["catalog-fallback"]
    assert "Пришлите фото таблицы пищевой ценности" in rich(fallback).html
    assert "Белки" in rich(screens["saved-dish-detail"]).html
    assert keyboard(screens["saved-dish-detail"], 1).inline_keyboard[0][0].text == "Записать"
    assert "Оценка по дневнику пока недоступна" in rich(screens["stats"]).html
    assert "Записывайте всё, что едите и пьёте" in rich(screens["stats"]).html
    assert "К отзыву приложатся сведения" in rich(screens["feedback-review"]).html
