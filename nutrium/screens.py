"""Russian-language screen presentation shared by Telegram delivery paths."""

from dataclasses import dataclass, field
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select

from nutrium.analytics import energy_status
from nutrium.application import DRAFT_TTL, TRACKER_COPY
from nutrium.config import TEMPORARY_LINK
from nutrium.domain import METRICS, Food, Nutrition, ProfileData, RuleError, eer, rounded
from nutrium.inputs import CITIES
from nutrium.onboarding import onboarding_groups, onboarding_step, planned_profile
from nutrium.policy import profile_mode
from nutrium.presentation import TelegramDiary as Diary
from nutrium.storage import Day, Draft, Entry, SavedMeal, TimeSetting

LABELS = {"kcal": "Калории", "protein": "Белки", "fat": "Жиры", "carbs": "Углеводы"}
UNITS = {"g": "г", "ml": "мл", "serving": "порц."}
ACTIVITY = {
    "inactive": "Слегка активный",
    "low": "Умеренно активный",
    "active": "Активный",
    "very": "Очень активный",
}
GOALS = {"maintain": "Поддержание веса", "lose": "Снижение веса", "gain": "Набор веса"}
MODES = {
    "standard": "Стандартный режим",
    "tracker": "Только дневник",
}
FORMATS = {
    "food": (
        "Название; количество; г, мл или порц.; ккал; белки; жиры; углеводы. "
        "Укажите пищевую ценность на это количество. Для порции можно дописать её вес в граммах.\n\n"
        "Например: Творог; 150; г; 180; 24; 7; 5"
    ),
    "weight": "Напишите вес. За другой день добавьте дату в то же сообщение.\n\nНапример: «76,2 кг», «76,2 кг вчера» или «76,2 кг 24.11.2026».",
    "height": "Напишите свой рост. Для записи за другой день укажите дату.\n\nНапример: «174,5 см».",
    "quantity": "Введите новое количество.\n\nНапример, 60 г.",
    "nutrition": "Укажите только значения, которые хотите изменить.\n\nНапример: ккал=150; белки=10; жиры=3; углеводы=20",
    "move": "На какой день перенести запись?\n\nНапример, «вчера» или «24 ноября».",
    "date": "Какой день показать?\n\nНапример, «вчера» или «24 ноября».",
    "search": "Введите название блюда или его часть.",
    "clock": "Напишите ваш город.\n\nНапример, «Новосибирск».",
    "day_start": "Напишите, во сколько начинается день в дневнике.\n\nНапример, «04:00».",
    "pins": (
        "Напишите, какие цели хотите задать сами. Остальные пересчитаются автоматически. "
        "Чтобы цели снова считались автоматически, напишите «сбросить».\n\n"
        "Например, «хочу 160 г белка в день»."
    ),
    "schedule": "Когда присылать отчёт?\n\nНапример, «по воскресеньям в семь вечера».",
    "reminder": "Когда напоминать о взвешивании?\n\nНапример, «каждый день в 8 утра».",
    "barcode": "Введите цифры штрихкода или пришлите фото этикетки.",
    "recipe": (
        "Название; вес готового блюда в г; вес порции в г; ккал; белки; жиры; углеводы. "
        "Укажите пищевую ценность на весь рецепт. При желании допишите число порций."
        "\n\nНапример: Запеканка; 800; 200; 1200; 100; 40; 110; 4"
    ),
    "ratio": "Введите, сколько граммов весит 1 мл продукта.\n\nНапример, 1,03.",
}
FORM_TITLES = {
    "food": "Ручная запись",
    "manual_food": "Ручная запись",
    "weight": "Запись веса",
    "height": "Запись роста",
    "quantity": "Количество",
    "nutrition": "Калории, белки, жиры и углеводы",
    "move": "Перенос записи",
    "date": "Дата дневника",
    "search": "Поиск блюд",
    "clock": "Часовой пояс",
    "day_start": "Начало дня",
    "pins": "Дневные цели",
    "schedule": "Время отчёта",
    "reminder": "Время напоминания",
    "barcode": "Штрихкод",
    "recipe": "Новый рецепт",
    "ratio": "Граммы на миллилитр",
}
BACK = ("Назад", "back")
TODAY = ("На главную", "today")
CANCEL = ("Отмена", "cancel")
CORRECTION = "Чтобы уточнить или дополнить запись, напишите прямо в чат, что изменить."
OBSERVATION_HINT = (
    "Записывайте всё, что едите и пьёте, и по возможности указывайте размер порций. "
    "Для сравнения веса взвешивайтесь регулярно в похожих условиях, например утром до завтрака."
)
FEEDBACK_CONTEXT = (
    "К отзыву приложатся сведения об открытом экране и недавних действиях без текста "
    "переписки, содержимого фото и голосовых сообщений или записей дневника."
)
MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
DIARY_PAGE = 4
MEALS_PAGE = 3
FEEDBACK_PAGE = 6


@dataclass
class NutritionBlock:
    value: str | None
    macros: list[tuple[str, str, str | None]]
    bar: str | None = None

    def plain_text(self):
        lines = ["  ".join(filter(None, (self.value, self.bar)))]
        lines.extend(
            f"{label} · {value}" + (f"  {bar}" if bar else "") for label, value, bar in self.macros
        )
        return "\n".join(filter(None, lines))


@dataclass
class Screen:
    text: str = ""
    buttons: list[list[tuple[str, str]]] = field(default_factory=list)
    image: bytes | None = None
    photo_id: str | None = None
    title: str | None = None
    subtitle: str | None = None
    styles: dict[str, str] = field(default_factory=dict)
    notice: str | None = None
    error: str | None = None
    image_alt: str | None = None
    sections: list[tuple[str, str | NutritionBlock]] = field(default_factory=list)
    secondary: list[list[tuple[str, str]]] = field(default_factory=list)
    value: str | None = None
    bar: str | None = None
    macros: list[tuple[str, str, str | None]] = field(default_factory=list)
    references: list[tuple[str, str, list[tuple[str, str]]]] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)
    temporary: bool = False
    emphasis: str | None = None
    hint: str | None = None
    lead: str | None = None
    hero: str | None = None
    image_first: bool = False
    action_links: list[tuple[str, str]] = field(default_factory=list)
    closing: str | None = None
    compact_date: bool = False

    def plain_text(self, *, format_block=None):
        blocks = [
            (block, False)
            for block in [
                self.title,
                self.hero,
                self.subtitle,
                f"Проверьте ввод\n\n{self.error}" if self.error else None,
                self.notice,
                self.lead,
                NutritionBlock(self.value, self.macros, self.bar).plain_text(),
                self.emphasis,
                self.text,
                *(
                    "\n\n".join(
                        filter(
                            None,
                            (
                                title,
                                body.plain_text() if isinstance(body, NutritionBlock) else body,
                            ),
                        )
                    )
                    for title, body in self.sections
                ),
                self.closing,
            ]
        ]
        blocks.append((self.hint, True))
        if self.references:
            blocks.append(("Научная основа", False))
            blocks.extend(
                ("\n".join([heading, body, *(f"{label} — {url}" for label, url in links)]), False)
                for heading, body, links in self.references
            )
        if self.links:
            blocks.append(("\n".join(f"{label} — {url}" for label, url in self.links), False))
        if self.action_links:
            blocks.append(("\n".join(label for label, _ in self.action_links), False))
        blocks = [(block.strip(), italic) for block, italic in blocks if block and block.strip()]
        text = "\n\n".join(block for block, _ in blocks)
        lines = [line for line in text.splitlines() if line.strip()]
        if format_block:
            if len(lines) == 2:
                return "\n".join(
                    format_block(line, italic)
                    for block, italic in blocks
                    for line in block.splitlines()
                    if line.strip()
                )
            return "\n\n".join(format_block(block, italic) for block, italic in blocks)
        return "\n".join(lines) if len(lines) == 2 else text


def nutrition(values):
    def grams(value):
        return f"{value:.1f}".removesuffix(".0").replace(".", ",") + " г"

    kcal = f"{format_number(values['kcal'])} ккал"
    macros = [(LABELS[key], grams(values[key]), None) for key in METRICS[1:]]
    return NutritionBlock(kcal, macros)


def absolute_date(value, *, year=False):
    if isinstance(value, str):
        value = date.fromisoformat(value)
    suffix = f" {value.year} года" if year else ""
    return f"{value.day} {MONTHS[value.month - 1]}{suffix}"


def food_name(food):
    return f"{food.name} · {portion_description(food).split(chr(10), 1)[0]}"


WAITING = {
    "food": (
        "Обрабатываю сообщение…",
        "Распознаю продукты…",
        "Оцениваю пищевую ценность…",
        "Подготавливаю результат…",
    ),
    "onboard": (
        "Обрабатываю ответ…",
        "Анализирую ваш ответ…",
        "Уточняю информацию…",
        "Подготавливаю результат…",
    ),
    "edit": (
        "Обрабатываю сообщение…",
        "Учитываю изменения…",
        "Подготавливаю изменения…",
        "Подготавливаю результат…",
    ),
    "voice": ("Распознаю голосовое сообщение…", "Обрабатываю запись…", "Подготавливаю текст…"),
}


def waiting_screen(context, index=0):
    phrases = WAITING[context]
    return Screen(phrases[index % len(phrases)], [[CANCEL]], temporary=True)


def date_caption(label, today):
    value = date.fromisoformat(label)
    caption = f"{value.day} {MONTHS[value.month - 1]}"
    relative = {-2: "Позавчера", -1: "Вчера", 0: "Сегодня", 1: "Завтра", 2: "Послезавтра"}
    offset = (value - today).days
    if offset in relative:
        return relative[offset]
    weekdays = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
    if value.year != today.year:
        caption += f" {value.year} года"
    return f"{caption}, {weekdays[value.weekday()]}"


def display_date(app, label):
    return date_caption(label, app.diary_today)


def decimal(value):
    return f"{value:g}".replace(".", ",")


def progress_bar(actual, target, width):
    if target is None or target <= 0:
        return None
    filled = (
        width
        if actual >= target
        else max(int(rounded(actual) > 0), int(max(0, actual / target) * width))
    )
    return "▰" * filled + "▱" * (width - filled)


def format_number(number):
    return f"{rounded(number):,}".replace(",", "\u202f")


def nutrient_display(actual, target, unit, width):
    if target is None or target <= 0:
        return f"{format_number(actual)} {unit}", None
    # Do not display an apparent 100% beside a bar that has not reached the goal.
    shown = int(actual) if actual < target and rounded(actual) == rounded(target) else actual
    return f"{format_number(shown)}/{format_number(target)} {unit}", progress_bar(
        0 if not rounded(shown) else actual, target, width
    )


def page_controls(offset, size, total, action):
    controls = []
    label = {"meal_page": "Блюда", "feedback_page": "Отзывы"}.get(action, "Записи")
    if offset:
        controls.append((f"‹ {label}", f"{action}:{max(0, offset - size)}"))
    if offset + size < total:
        controls.append((f"{label} ›", f"{action}:{offset + size}"))
    return [controls] if controls else []


def page_offset(state, total, size):
    return min(max(0, state.get("offset", 0)), max(0, total - 1)) // size * size


def item_button(name, number, action):
    caption = " ".join(name.split())
    prefix = f"{number}. "
    room = 30 - len(prefix)
    if len(caption) > room:
        caption = f"{caption[: room - 1]}…"
    return (f"{prefix}{caption}", action)


def age_unit(age):
    return (
        "лет"
        if 11 <= age % 100 <= 14
        else "год"
        if age % 10 == 1
        else "года"
        if age % 10 in (2, 3, 4)
        else "лет"
    )


def training_summary(profile):
    kind = {
        "strength": "силовые",
        "running": "бег",
        "cycling": "велосипед",
        "swimming": "плавание",
        "endurance": "тренировки на выносливость",
        "mixed": "разные виды",
        "other": "силовые" if profile.resistance_training else None,
    }.get(profile.training_kind)
    count = profile.training_sessions
    if count is None and profile.training_kind in (None, "strength"):
        count = profile.strength_sessions
    name = profile.training_label or kind
    if profile.resistance_training and name and profile.training_kind != "strength":
        name = f"{name}, включая силовые" if name != "силовые" else name
    pieces = [name or "силовые"] if name or profile.resistance_training else []
    if count:
        word = "раза" if count % 10 in (2, 3, 4) and not 12 <= count <= 14 else "раз"
        pieces.append(f"{count} {word} в неделю")
    if profile.training_minutes:
        pieces.append(f"по {profile.training_minutes} мин")
    if level := {
        "light": "лёгкая нагрузка",
        "moderate": "умеренная нагрузка",
        "vigorous": "интенсивная нагрузка",
    }.get(profile.training_intensity):
        pieces.append(level)
    return ", ".join(pieces)


def portion_line(food):
    if food.unit == "serving":
        if food.serving_mass:
            return f"{food.name} — {decimal(food.amount * food.serving_mass)} г"
        return food.name
    return f"{food.name} — {decimal(food.amount)} {UNITS[food.unit]}"


def portion_description(food):
    value = f"{decimal(food.amount)} {UNITS[food.unit]}"
    if food.unit == "serving" and food.serving_mass:
        value += f" ({decimal(food.amount * food.serving_mass)} г)"
    if food.ingredients:
        value += "\n\n" + "\n".join(portion_line(item) for item in food.ingredients)
    return value


def day_line(app, day):
    return display_date(app, day.label)


def onboarding(app):
    state = app.account.questionnaire or {}
    step, total, field = onboarding_step(app, state)
    stage_labels = {
        "birth": "Возраст и пол",
        "sex": "Возраст и пол",
        "height": "Рост и вес",
        "weight": "Рост и вес",
        "activity": "Обычная неделя",
        "strength": "Обычная неделя",
        "goal": "Ваша цель",
        "zone": "Часовой пояс",
        "risk": "Особые обстоятельства",
    }
    questions = {
        "birth": ("Сколько вам лет?", []),
        "risk": (
            ("Есть ли обстоятельства, которые важно учесть?"),
            [[("Особых обстоятельств нет", "ob:none")]],
        ),
        "sex": (
            "Выберите пол для расчёта потребности в энергии.",
            [[("Мужской", "ob:male"), ("Женский", "ob:female")]],
        ),
        "height": ("Какой у вас рост и сколько вы сейчас весите?", []),
        "weight": ("Введите вес в кг.", []),
        "activity": (
            (
                "Как обычно проходит ваша неделя?\n\n"
                "Расскажите, насколько много вы двигаетесь, как проводите день и занимаетесь ли спортом. "
                "Если отслеживаете шаги, укажите их среднее количество."
            ),
            [],
        ),
        "strength": (
            (
                "Есть ли в ваших тренировках силовые упражнения?"
                if state.get("training_kind") or state.get("training_sessions")
                else "Какие тренировки обычно бывают за неделю?"
            ),
            [[("Есть силовые", "ob:yes"), ("Без силовых", "ob:no")], [("Пропустить", "ob:skip")]],
        ),
        "goal": (
            ("Выберите цель. Если хотите, укажите желаемый вес и темп сообщением."),
            [
                [("Снизить вес", "ob:lose"), ("Поддерживать вес", "ob:maintain")],
                [("Набрать вес", "ob:gain")],
            ],
        ),
        "zone": (
            "В каком городе вы живёте? Это нужно, чтобы правильно определять даты записей.",
            [[("Москва", "ob:moscow"), ("Новосибирск", "ob:novosibirsk")]],
        ),
    }
    cancel = [[CANCEL]]
    if state.get("_pending_key"):
        return waiting_screen("onboard")
    if field != "review":
        question, buttons = questions[field]
        if state.get("_question"):
            question, buttons = state["_question"], []
        lead, _, rest = question.partition("\n\n")
        single = bool(state.get("_edit_field"))
        examples = {
            "height": "Например, 180 см и 75 кг.",
            "activity": (
                "Например: учусь, большую часть дня сижу, до университета добираюсь "
                "пешком, дважды в неделю тренируюсь в зале по часу."
            ),
            "goal": "Например, «снижение, цель 72 кг, темп −0,3 кг/нед».",
            "risk": "Например, беременность, кормление грудью или расстройство пищевого поведения.",
        }
        return Screen(
            rest,
            [*buttons, *cancel],
            subtitle=None if single else f"Этап {step} из {total} · {stage_labels[field]}",
            emphasis=lead,
            hint=examples.get(field) if not state.get("_question") else None,
        )
    profile, target, pins, note, keep = planned_profile(app)
    result = eer(app.effective_profile(profile), app.today)
    mode = profile_mode(profile, app.today, synthetic=app.settings.synthetic)
    age = profile.age(app.today)
    lines = [f"Возраст · {age} {age_unit(age)}"] if age is not None else []
    if profile.sex:
        lines.append(f"Пол для расчёта · {'мужской' if profile.sex == 'male' else 'женский'}")
    if profile.activity:
        lines.append(f"Активность · {ACTIVITY[profile.activity].lower()}")
        if training := training_summary(profile):
            lines.append(f"Тренировки · {training}")
    if mode != "tracker":
        goal = GOALS[profile.goal]
        if profile.goal_weight:
            goal += f" · {decimal(profile.goal_weight)} кг"
        if profile.pace:
            goal += f" · {decimal(profile.pace)} кг в неделю"
        lines.append(f"Цель · {goal.lower()}")
    if profile.height or profile.weight:
        height = f"{profile.height:g} см" if profile.height else "—"
        weight = f"{profile.weight:g} кг" if profile.weight else "—"
        lines[2:2] = [f"Рост · {height}", f"Вес · {weight}"]
    context = TRACKER_COPY if mode == "tracker" else None
    calculations = []
    shown_target = target or (app.target() if keep else None)
    if shown_target:
        values = target.model_dump() if target else app.target_values(shown_target)
        calculations.append(
            (
                "Рекомендуемая дневная цель" if target else "Текущая цель",
                nutrition(values),
            )
        )
    if result and shown_target:
        calculations.append(
            (
                "",
                (
                    f"Чтобы вес оставался примерно стабильным, "
                    f"нужно около {format_number(app.learned_maintenance(profile) or result[0])} ккал в день."
                ),
            )
        )
    if note and mode != "tracker":
        calculations.append(("", note))
    can_confirm = target or keep or mode == "tracker"
    buttons = [[("Исправить ответы", "ob:fix")], *cancel]
    if can_confirm:
        buttons.insert(0, [("Применить цель" if target else "Готово", "ob:confirm")])
    if pins:
        lines.append(
            "Задано вручную · " + ", ".join(f"{LABELS[key]} {val}" for key, val in pins.items())
        )
        if not target and not keep and profile.mode(app.today) != "tracker":
            buttons.insert(1, [("Рассчитать все цели автоматически", "ob:reset_pins")])
    if state.get("_reset_pins"):
        removed = app.target_preferences()
        lines.append(
            "При подтверждении автоматически пересчитаются "
            + ", ".join(f"{LABELS[key]} {val}" for key, val in removed.items())
        )
    sections = calculations
    if context:
        sections.append(("Что будет доступно", context))
    return Screen(
        "\n".join(lines),
        buttons,
        title="Результаты анкеты",
        styles={"ob:confirm": "success"},
        sections=sections,
    )


def access_screen(app):
    access = app.access()
    text = {
        "onboarding": "Пробные 10 дней начнутся после подтверждения анкеты.",
        "expired": "Срок доступа истёк. Дневник сохранён.",
        "blocked": "Сейчас Nutrium доступен участникам закрытого пилота.",
        "trial": "Пробный доступ.",
        "paid": "Доступ активен.",
    }[access]
    until = app.account.paid_until if access == "paid" else app.account.trial_until
    if until and access in ("paid", "trial"):
        zone = ZoneInfo(app.config_at(app.now).zone)
        text += f" Доступ до {until.astimezone(zone):%d.%m.%Y %H:%M}."
    text += "\n\n" + data_use_notice(app)
    actions = [[("Удаление аккаунта", "delete")]]
    if app.profile:
        actions.insert(0, [("Скачать свои данные", "data_export")])
    if access not in ("expired", "blocked"):
        actions.insert(0, [("Очистка дневника", "clear")])
    return Screen(
        text,
        [] if access in ("expired", "blocked") else [[BACK]],
        title="Доступ и данные",
        secondary=actions,
        links=[
            (
                "Поддержка · временная ссылка"
                if app.settings.support_url == TEMPORARY_LINK
                else "Поддержка",
                app.settings.support_url,
            )
        ],
    )


def draft_screen(app, data):
    draft = app.owned(Draft, data["id"])
    if draft.state != "open" or draft.updated + DRAFT_TTL <= app.now:
        return Screen("Опишите еду или пришлите фото.", [[TODAY]], title="Запись закрыта")
    details = draft.data
    if details.get("processing"):
        return waiting_screen("edit" if draft.kind in ("edit", "meal") else "food")
    if details.get("ambiguous"):
        return day_selection(app, details["ambiguous"])
    if draft.kind == "reference":
        references = [app.owned(Entry, key) for key in details.get("candidates", [])]
        return Screen(
            "Уточните, какую запись вы имели в виду.",
            [
                *[
                    [item_button(entry.data["name"], i, f"ref:{entry.id}")]
                    for i, entry in enumerate(references, 1)
                ],
                [CANCEL],
            ],
            title="Выбор записи",
        )
    subtitle = None
    if draft.kind in ("measure", "edit", "move", "delete_entry"):
        day = app.resolve_day(details.get("day"))
        subtitle = display_date(app, day.label)
    title = {
        "food": "Новая запись",
        "measure": "Запись веса" if details.get("metric") == "weight" else "Запись роста",
        "edit": "Изменение записи",
        "move": "Перенос записи",
        "delete_entry": "Удаление записи",
        "target": "Новая цель",
        "meal": "Сохранённое блюдо",
        "settings": "Проверка настроек",
    }[draft.kind]
    lines, sections, choices = [], [], []
    removing = draft.kind == "delete_entry" or bool(details.get("delete"))
    if draft.kind == "meal" and removing:
        title = "Удаление блюда"
    elif draft.kind == "meal":
        title = (
            "Изменение блюда" if details.get("meal_id") else details.get("name") or "Новое блюдо"
        )
    neutral = app.neutral_diary
    previous_foods = [Food.from_snapshot(food) for food in details.get("old_items", [])]
    before = []
    if draft.kind in ("edit", "move", "delete_entry"):
        old = app.owned(Entry, details["entry"])
        old_food = Food.from_snapshot(old.data) if old.kind == "food" else None
        preview = (
            food_name(old_food)
            if old_food
            else f"{decimal(old.data['value'])} {'кг' if old.kind == 'weight' else 'см'}"
        )
        if draft.kind == "move":
            subtitle = None
            lines.extend(
                (
                    preview,
                    f"Из дня · {day_line(app, app.owned(Day, old.day))}",
                    f"В день · {day_line(app, day)}",
                )
            )
            if replacement := details.get("replacement"):
                lines.append(f"Будет заменено измерение · {decimal(replacement['value'])}")
        elif old_food:
            previous_foods.append(old_food)
        else:
            before.append(preview)
        if draft.kind == "move" and old_food and not neutral:
            sections.append(("Пищевая ценность", nutrition(old_food.actual().model_dump())))
    items = details.get("items", [])
    if draft.kind == "meal" and len(items) == 1 and details.get("name"):
        items = [Food.from_snapshot(items[0]).change(name=details["name"]).snapshot()]
    nutrients = None
    if draft.kind == "meal" and not removing:
        before = []
        foods = [Food.from_snapshot(food) for food in items]
        after = []
        if foods:
            if len(foods) == 1:
                food = foods[0]
                after = [food_name(food)]
                if not details.get("meal_id"):
                    title = food.name
                if food.ingredients:
                    sections.append(
                        ("Состав", "\n".join(portion_line(part) for part in food.ingredients))
                    )
            else:
                after = [portion_line(food) for food in foods]
            if not neutral:
                nutrients = nutrition(
                    Nutrition.total([food.actual() for food in foods]).model_dump()
                )
    else:
        after = [food_name(Food.from_snapshot(food)) for food in items]
        if draft.kind in ("food", "edit") and items and not neutral:
            nutrients = nutrition(
                Nutrition.total([Food.from_snapshot(food).actual() for food in items]).model_dump()
            )
    if len(items) > 1 and not neutral and draft.kind != "meal":
        after = [f"{i}. {line}" for i, line in enumerate(after, 1)]
    if draft.kind == "measure":
        kind = details["metric"]
        unit = "кг" if kind == "weight" else "см"
        old = next((e for e in app.entries(day) if e.kind == kind), None)
        if old:
            before.append(f"{decimal(old.data['value'])} {unit}")
        after.append(f"{decimal(details['value'])} {unit}")
    if draft.kind == "target":
        old = app.target()
        if old:
            sections.append(("Сейчас", nutrition(app.target_values(old))))
        sections.append(("После подтверждения", nutrition(details["target"])))
        details_lines = []
        if details.get("check"):
            details_lines.append(
                "По дневнику уточнилась оценка калорий, нужных для сохранения веса."
            )
        if details.get("protein_adjusted"):
            details_lines.append("Цель по белку скорректирована с учётом допустимых границ КБЖУ.")
        if details.get("clamped"):
            details_lines.append("Цель скорректирована с учётом допустимых границ.")
        if details.get("transition"):
            details_lines.append(
                "Новая цель заметно отличается от текущей. Проверьте её перед применением."
            )
        if distribution := details.get("distribution"):
            details_lines.append(
                "Вне справочных долей · " + ", ".join(LABELS[key] for key in distribution)
            )
        requested = details.get("requested_kcal")
        if requested is not None and requested != details["target"]["kcal"]:
            details_lines.append(
                f"С учётом энергии из белков, жиров и углеводов · {requested} → {details['target']['kcal']} ккал"
            )
        if details["pins"]:
            details_lines.append(
                "Задано вручную · "
                + ", ".join(f"{LABELS[key]} {value}" for key, value in details["pins"].items())
            )
        if old and details["pins"] != old.details["pins"]:
            previous = old.details["pins"]
            changed = [
                f"{LABELS[key]}: {previous.get(key, '—')} → {details['pins'].get(key, '—')}"
                for key in METRICS
                if previous.get(key) != details["pins"].get(key)
            ]
            details_lines.append("Ручные значения · " + ", ".join(changed))
        if details_lines:
            sections.append(("Детали цели", "\n".join(details_lines)))
    if previous_foods and (removing or draft.kind == "edit"):
        heading = "Удаляемая запись" if removing else "До изменения"
        sections.extend(
            (
                f"{heading} · {food_name(food)}",
                "" if neutral else nutrition(food.actual().model_dump()),
            )
            for food in previous_foods
        )
    if before:
        comparison = [("Удаляемая запись" if removing else "Сейчас", "\n".join(before))]
        if after:
            comparison.append(("После подтверждения", "\n".join(after)))
        sections[:0] = comparison
    else:
        lines.extend(after)
    if details.get("summary"):
        lines.append(details["summary"])
    if not neutral and details.get("model_answer"):
        lines.append(details["model_answer"])
    if (label := details.get("pending")) and not details.get("question"):
        if any(value is None for value in label["nutrition"].values()):
            lines.append("Пришлите фото всей таблицы или укажите недостающие значения.")
        elif label.get("serving_mass") and not neutral:
            lines.append(
                f"Укажите, сколько вы съели.\n\nНапример, «{decimal(label['serving_mass'])} г»."
            )
        else:
            lines.append("Укажите, сколько вы съели.")
    if details.get("question"):
        lines.append(details["question"])
    pending = details.get("pending") or details.get("question") or details.get("processing")
    confirm = f"ok:{draft.version}"
    label = {
        "delete_entry": "Удалить запись",
        "meal": "Удалить блюдо" if removing else "Сохранить блюдо",
        "target": "Применить цель",
        "food": "Записать",
        "edit": "Сохранить изменения",
        "measure": "Заменить вес" if details.get("metric") == "weight" else "Заменить рост",
        "move": "Перенести и заменить" if details.get("replacement") else "Перенести запись",
        "settings": "Сохранить настройки",
    }.get(draft.kind, "Подтвердить")
    hint = None
    if not removing and (
        draft.kind in ("edit", "meal") and items or draft.kind == "food" and not pending
    ):
        hint = CORRECTION
    if draft.kind == "measure" and not pending and not removing:
        choices.append([("Исправить", "revise")])
    if draft.kind == "target":
        choices.append([("Оставить текущую цель", "dismiss")])
    if not pending and not details.get("unchanged"):
        choices.insert(0, [(label, confirm)])
    lead = None
    emphasis = None
    uncertainty = details.get("uncertainty") or []
    if draft.kind in ("food", "meal", "edit") and not removing:
        lead = "\n".join(after) or None
        if not before:
            lines = lines[len(after) :]
        if draft.kind == "meal" and details.get("meal_id"):
            emphasis = "Что хотите изменить?"
            lines.insert(
                0,
                "Опишите изменения текстом или голосовым сообщением."
                if app.settings.voice_available
                else "Опишите изменения текстом.",
            )
            hint = "Например: «Переименуй в хлеб» или «Измени массу на 100 г»."
    if not neutral and uncertainty:
        hint = "\n\n".join([*uncertainty, *([hint] if hint else [])])
    body = "\n\n".join(lines)
    buttons = [*choices, [("Назад", "cancel"), TODAY]]
    if draft.kind == "meal" and details.get("meal_id") and not removing:
        buttons = [*choices, [CANCEL, TODAY]]
    return Screen(
        body,
        buttons,
        title=title,
        lead=lead,
        emphasis=emphasis,
        value=nutrients.value if nutrients else None,
        macros=nutrients.macros if nutrients else [],
        subtitle=subtitle,
        styles={confirm: "danger" if removing else "success"} if choices and not pending else {},
        sections=sections,
        hint=hint,
    )


def day_selection(app, matches):
    options = []
    for i, key in enumerate(matches, 1):
        day = app.owned(Day, key)
        config = app.owned(TimeSetting, day.config)
        start = day.start.astimezone(ZoneInfo(config.zone))
        offset = start.strftime("%H:%M")
        options.append((i, f"{start:%d.%m %H:%M} · {offset}", key))
    return Screen(
        "Эта дата встречается в дневнике несколько раз из-за смены часового пояса.",
        [
            *[[item_button(label, i, f"pick:{key}")] for i, label, key in options],
            [CANCEL],
        ],
        title="Уточнение даты",
        sections=[("Начало дня", "\n".join(f"{i}. {label}" for i, label, _ in options))],
    )


def statistics(app):
    app.require_diary()
    if app.neutral_diary:
        raise RuleError("Статистика недоступна с вашими настройками.")
    data = energy_status(app) if app.mode != "tracker" else {}
    estimate, initial = data.get("estimate"), data.get("initial")
    last = data.get("check")
    lines = []
    if estimate is not None:
        lines.append(
            f"Для поддержания веса · около {format_number(estimate)} ккал в день по дневнику"
        )
    elif initial is not None:
        lines.append(f"Для поддержания веса · около {format_number(initial)} ккал в день по анкете")
    target = data.get("target")
    sections = []
    if target:
        sections.append(("Дневная цель", nutrition(app.target_values(target))))
    buttons = [[("Вес", "chart:weight"), ("Питание", "chart:kcal")]]
    styles = {}
    if data:
        buttons.append([("Расход калорий", "chart:estimate")])
        buttons.append([("Получить отчёт", "report_now")])
        if report := data.get("report"):
            buttons.append([("Последний отчёт", f"report:{report.id}")])
    if last and data.get("published") and last.id == data["published"].id:
        buttons.insert(0, [("Проверить новую цель", "proposal")])
        styles["proposal"] = "primary"
        if target and "kcal" in target.details.get("pins", {}):
            buttons.append([("Рассчитать калории снова", "proposal_kcal")])
    if data.get("goal_reached"):
        lines.append("По нескольким измерениям вы достигли выбранного веса.")
        buttons.append([("Выбрать новую цель", "review_goal")])
    if app.personal_guidance and estimate is None:
        reason = (last.data.get("reason") if last else None) or (
            "Для первой оценки нужно несколько недель записей о питании и весе."
        )
        sections.append(
            (
                "Оценка по дневнику пока недоступна",
                f"{reason}\n\n{OBSERVATION_HINT}",
            )
        )
    if app.mode == "standard" and app.profile.age(app.today) in range(14, 19):
        buttons.append([("Записать рост", "form:height")])
    return Screen(
        "\n".join(lines),
        [*buttons, [TODAY]],
        title="Статистика",
        styles=styles,
        sections=sections,
    )


def today_screen(app):
    app.require_diary()
    day = app.day_at(app.now)
    entries = app.entries(day)
    buttons = []
    styles = {}
    if app.can_weigh and not any(entry.kind == "weight" for entry in entries):
        buttons.append([("Записать вес", "form:weight")])
        styles["form:weight"] = "primary"
    buttons.append([("История", "diary"), ("Сохранённые блюда", "meals")])
    if app.neutral_diary:
        buttons.append([("Настройки", "settings")])
    else:
        buttons.append([("Статистика", "stats"), ("Настройки", "settings")])
    value, bar, macros = None, None, []
    if not app.neutral_diary:
        total = app.food_total(entries).model_dump()
        target = app.target_values(app.target()) or {}
        value, bar = nutrient_display(total["kcal"], target.get("kcal"), "ккал", 9)
        value = value.replace("/", " / ")
        macros = [
            (LABELS[key], *nutrient_display(total[key], target.get(key), "г", 7))
            for key in METRICS
            if key != "kcal"
        ]
    return Screen(
        buttons=buttons,
        hint=(
            "Опишите еду, пришлите фото или запишите голосовое сообщение."
            if app.settings.voice_available
            else "Опишите еду или пришлите фото."
        ),
        title=f"Сегодня · {absolute_date(app.today)}",
        compact_date=bool(bar),
        styles=styles,
        value=value,
        bar=bar,
        macros=macros,
    )


def diary_screen(app, state):
    app.require_diary()
    day = app.resolve_day(state.get("day"))
    app.close_day(day)
    measurements = state["name"] == "measurements"
    if measurements and not app.can_weigh:
        raise RuleError(TRACKER_COPY)
    entries = [entry for entry in app.entries(day) if (entry.kind != "food") == measurements]
    size = DIARY_PAGE if measurements else 7
    if not measurements:
        entries.sort(key=lambda entry: (entry.confirmed, entry.id), reverse=True)
    offset = page_offset(state, len(entries), size)
    page = entries[offset : offset + size]
    buttons = []
    for entry in page:
        if entry.kind == "food":
            amount = f"{decimal(entry.data['amount'])} {UNITS[entry.data['unit']]}"
            name = " ".join(entry.data["name"].split())
            if len(name) > 33:
                name = f"{name[:32].rstrip()}…"
            label = f"{name} · {amount}"
        else:
            label, unit = ("Вес", "кг") if entry.kind == "weight" else ("Рост", "см")
            label = f"{label} · {decimal(entry.data['value'])} {unit}"
        buttons.append([(label, f"entry:{entry.id}")])
    buttons.extend(page_controls(offset, size, len(entries), "page"))
    dates = [("‹ День", f"prev:{day.id}")]
    if day.start < app.day_at(app.now).start:
        dates.append(("День ›", f"next:{day.id}"))
    buttons.extend([dates, [("Выбрать дату", "form:date")]])
    title = "Измерения" if measurements else "История"
    text = "Записей пока нет."
    if entries:
        text = (
            "Нажмите на запись, чтобы изменить её."
            if measurements
            else "Нажмите на запись, чтобы управлять ею."
        )
    if (
        not measurements
        and not state.get("select_meal")
        and day.closed
        and app.mode != "tracker"
        and (entries or day.status == "incomplete")
    ):
        if day.status == "incomplete":
            text += "\n\nДень отмечен как неполный."
            buttons.append([("Снять отметку", "intake_status:clear")])
        else:
            buttons.append([("Записано не всё", "intake_status:incomplete")])
    return Screen(
        text,
        buttons,
        title=f"{title} · {display_date(app, day.label)}",
    )


def entry_screen(app, state):
    entry = app.owned(Entry, state["id"])
    buttons = [[("Удалить запись", "remove_entry")]]
    hint = None
    metrics = None
    if entry.kind == "food":
        hint = (
            "Чтобы изменить запись, напишите прямо в чат или отправьте голосовое сообщение."
            if app.settings.voice_available
            else "Чтобы изменить запись, напишите прямо в чат, что исправить."
        )
        title = "Запись о питании"
        food = Food.from_snapshot(entry.data)
        text = food_name(food)
        if not app.neutral_diary:
            metrics = nutrition(food.actual().model_dump())

        buttons[:0] = [
            [("Записать повторно", "repeat_entry")],
            [("Добавить в сохранённые блюда", "save_meal")],
        ]
    else:
        if not app.can_weigh:
            raise RuleError("Измерения недоступны с вашими настройками.")
        title, unit = ("Запись веса", "кг") if entry.kind == "weight" else ("Запись роста", "см")
        text = f"{decimal(entry.data['value'])} {unit}"
        buttons.insert(0, [("Изменить", f"form:{entry.kind}"), ("Перенести", "form:move")])
    day = app.owned(Day, entry.day)
    return Screen(
        buttons=[*buttons, [BACK]],
        title=title,
        subtitle=None
        if entry.kind == "food" and day.id == app.day_at(app.now).id
        else display_date(app, day.label),
        styles={"repeat_entry": "primary"} if entry.kind == "food" else {},
        lead=text,
        value=metrics.value if metrics else None,
        macros=metrics.macros if metrics else [],
        hint=hint,
    )


def meals_screen(app, state):
    meals = app.db.scalars(
        select(SavedMeal)
        .where(SavedMeal.owner == app.owner)
        .order_by(SavedMeal.uses.desc(), SavedMeal.id)
    ).all()
    query = state.get("query", "")
    menu = [(meal.data["name"], f"meal:{meal.id}") for meal in meals]
    matches = [(name, action) for name, action in menu if query.casefold() in name.casefold()]
    offset = page_offset(state, len(matches), MEALS_PAGE)
    buttons = [[(name[:32], action)] for name, action in matches[offset : offset + MEALS_PAGE]]
    buttons.extend(page_controls(offset, MEALS_PAGE, len(matches), "meal_page"))
    if matches:
        text = ""
    elif query:
        text = "Блюда не найдены. Попробуйте другое название."
    else:
        text = (
            "Добавьте привычное блюдо или сохраните его из истории, чтобы быстро записывать снова."
        )
    if query:
        buttons.append([("Найти блюдо", "form:search"), ("Все блюда", "meals")])
        buttons.append([("Добавить блюдо", "form:food")])
    else:
        if matches:
            buttons.append([("Найти блюдо", "form:search")])
        buttons.append([("Добавить блюдо", "form:food")])
    return Screen(
        text,
        [*buttons, [TODAY]],
        title="Сохранённые блюда",
        subtitle=f"Поиск · {query}" if query else None,
        styles={} if matches else {"form:food": "primary"},
    )


def settings_screen(app):
    buttons = [[("Профиль", "onboard")]]
    if app.can_weigh:
        buttons.append([("Напоминания о взвешивании", "reminder:weight")])
    if app.mode != "tracker":
        buttons.append([("Дневные цели", "form:pins"), ("Отчёты", "schedule")])
    if not app.neutral_diary:
        theme = "тёмные" if app.account.settings.get("dark_charts", True) else "светлые"
        buttons.append([(f"Графики · {theme}", "chart_theme")])
    buttons.extend(
        [
            [("Часовой пояс", "form:clock"), ("Начало дня", "form:day_start")],
            [("Как работает Nutrium", "how"), ("Доступ и данные", "access")],
        ]
    )
    return Screen(
        "Дневник без персональных целей" if app.mode == "tracker" else "",
        [*buttons, [TODAY]],
        title="Настройки",
    )


def schedule_screen(app, state):
    from nutrium.scheduling import next_report

    upcoming = next_report(app)
    text = "Выберите, как часто получать отчёты."
    if upcoming:
        zone = ZoneInfo(app.config_at(app.now).zone)
        text += f"\n\nСледующий отчёт · {upcoming.astimezone(zone):%d.%m.%Y %H:%M}"
    else:
        text += "\n\nРасписание пока выключено."
    buttons = [[("Каждые 7 дней", "period:7"), ("Каждые 14 дней", "period:14")]]
    if upcoming:
        buttons.append([("Выключить отчёты", "period:0")])
    return Screen(text, [*buttons, [BACK]], title="Отчёты")


def reminder_time(app, key):
    value = app.account.settings.get(key, {})
    if not value.get("enabled"):
        return "выключены"
    days = value.get("weekdays", list(range(7)))
    weekdays = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
    frequency = "каждый день" if len(days) == 7 else ", ".join(weekdays[index] for index in days)
    return f"{frequency} в {value['hour']:02d}:{value['minute']:02d}"


def form_screen(app, state):
    field = state["field"]
    context = state.get("back", {}).get("name")
    title = FORM_TITLES[field]
    body = FORMATS["food" if field == "manual_food" else field]
    if field == "food":
        if context == "meal":
            title = "Изменение блюда"
        elif context == "meals":
            title = "Новое блюдо"
        elif context == "entry":
            title = "Замена записи"
        body = "Опишите блюдо и порцию или пришлите фото."
        if not app.neutral_diary:
            body += " Если знаете калории, белки, жиры и углеводы, укажите их."
    emphasis, hint, metrics = None, None, None
    choices = [[("Воскресенье, 19:00", "report_default")]] if field == "schedule" else []
    if field == "food" and context == "meals":
        choices.append([("Добавить из истории", "saved_history")])
        if app.settings.voice_available:
            body += " Можно голосом."
    if field == "weight":
        emphasis = "Напишите вес"
        body = "За другой день добавьте дату."
        hint = "Например: «76,2 кг», «76,2 кг вчера» или «76,2 кг 24.11.2026»."
    if field == "date":
        title, body = None, ""
        emphasis, hint = "Какой день показать?", "Например, «вчера» или «24 ноября»."
    if field == "pins":
        body = "Напишите, какие значения задать вручную. Автоматические значения пересчитаются."
        hint = "Например, «хочу 160 г белка в день»."
        if target := app.target():
            metrics = nutrition(app.target_values(target))
        choices.append([("Сбросить", "reset_pins")])
    if field in ("clock", "day_start"):
        config = app.config_at(app.now)
        local = app.now.astimezone(ZoneInfo(config.zone))
        if field == "clock":
            city = next(
                (name.capitalize() for name, zone in CITIES.items() if zone == config.zone), None
            )
            emphasis = f"{city} · {local:%H:%M}" if city else f"Сейчас {local:%H:%M}"
            body = "Местное время используется для напоминаний и определения границ дня в дневнике.\n\nНапишите ваш город."
            hint = "Например, «Москва»."
        else:
            emphasis = (
                f"Сейчас день начинается в {config.minute // 60:02d}:{config.minute % 60:02d}"
            )
            body = "Записи до этого времени относятся к предыдущему дню.\n\nНапишите новое время."
            hint = "Например, «01:00»."
    return Screen(
        body,
        [*choices, [BACK, TODAY]],
        title=title,
        emphasis=emphasis,
        hint=hint,
        value=metrics.value if metrics else None,
        macros=metrics.macros if metrics else [],
    )


def feedback_review_screen(app, state):
    photos = state.get("photos", [])
    text = state.get("text") or ""
    return Screen(
        f"{text}\n\nФото в отзыве · {len(photos)}\n\n"
        f"До отправки можно добавить текст или фото.\n\n{FEEDBACK_CONTEXT}",
        [[("Отправить отзыв", "feedback_send")], [CANCEL]],
        title="Ваш отзыв",
        photo_id=photos[0] if photos else None,
        image_alt="Фото, приложенное к отзыву" if photos else None,
        styles={"feedback_send": "success"},
    )


def pilot_intro():
    return Screen(
        "Вы участвуете в раннем тестировании Nutrium. Пользуйтесь ботом как обычно: "
        "записывайте еду и отслеживайте вес.\n\n"
        "Nutrium сохраняет недавние технические события, чтобы понять, что привело к ошибке.\n\n"
        "Например, время и тип действия, смену экрана, статус запроса к поставщику модели "
        "и результат доставки сообщения Telegram.\n\nТекст сообщений, содержимое фото и "
        "голосовых сообщений и записи дневника в эту историю не входят.\n\n"
        "Заметили ошибку или неудобство? Нажмите «Отзыв о боте» и расскажите, что произошло. "
        "Недавняя история действий и сведения об экране приложатся к отзыву автоматически. "
        "Можно добавить свои снимки экрана.\n\n"
        "Спасибо за участие в тестировании!",
        [[("Продолжить", "pilot_continue")]],
        title="Пилотное тестирование Nutrium",
        styles={"pilot_continue": "primary"},
    )


def data_use_notice(app):
    lines = ["Nutrium хранит идентификатор чата Telegram, ответы анкеты и записи дневника."]
    if not app.settings.synthetic:
        names = {"polza": "Polza", "nodul": "Nodul Router", "routerai": "RouterAI"}
        routes = [names.get(r.name, r.name) for r in app.settings.recognition_routes]
        if app.settings.polza_key.get_secret_value() and "Polza" not in routes:
            routes.insert(0, "Polza")
        if routes:
            lines.append(
                "Для распознавания еды и обработки запросов нужные фрагменты текста, "
                "фото и голосовых сообщений передаются через "
                + ", ".join(routes)
                + " поставщикам моделей. У сервисов и поставщиков могут действовать "
                "свои правила обработки и сроки хранения данных."
            )
        if app.settings.polza_key.get_secret_value():
            lines.append("Дополнительная история запросов Polza отключена.")
    if not app.settings.synthetic and app.settings.catalog_enabled:
        lines.append("Для поиска продукта Open Food Facts получает его штрихкод.")
    return " ".join(lines)


LEGAL_LABEL = "Условия использования и конфиденциальность"
WELCOME_IMAGE_ALT = "Здесь будет изображение с демонстрацией ключевых возможностей Nutrium"


def welcome_screen(app):
    pending = app.account.questionnaire is not None
    version = app.settings.published_legal_version
    action = f"onboard:{version}" if version else "onboard"
    buttons = [
        [("Начать" if version or not pending else "Продолжить анкету", action)],
        [("Подробнее о Nutrium", "how")],
    ]
    if pending and not version:
        buttons.append([("Начать заново", "restart")])
    inputs = (
        "Фото, текст или голосовое сообщение" if app.settings.voice_available else "Фото или текст"
    )
    return Screen(
        buttons=buttons,
        title="Nutrium",
        styles={action: "primary"},
        sections=[
            (
                "Индивидуальный подход",
                "Рассчитывает и уточняет вашу цель по калориям, опираясь на записи о съеденном и динамику веса. В основе расчёта — собственная методика, разработанная на основе научных исследований.",
            ),
            (
                "Просто отправьте, что съели",
                f"{inputs} — бот сам распознает продукты и рассчитает калории, белки, жиры и углеводы.",
            ),
        ],
        closing=(
            "Нажимая «Начать», вы принимаете условия использования и соглашаетесь на обработку персональных данных."
            if version
            else None
        ),
        action_links=[(LEGAL_LABEL, "legal")],
    )


def legal_screen(app):
    published = app.settings.published_legal_version
    return Screen(
        data_use_notice(app),
        [[BACK]],
        title=LEGAL_LABEL,
        sections=[]
        if published
        else [
            (
                "Документы готовятся",
                "Нажатие «Начать» открывает анкету и не считается согласием на обработку данных.",
            ),
        ],
        links=list(app.settings.legal_links.items()) if published else [],
    )


def how_screen(app):
    inputs = (
        "Пришлите фотографию еды, опишите её текстом или запишите голосовое сообщение."
        if app.settings.voice_available
        else "Пришлите фотографию еды или опишите её текстом."
    )
    return Screen(
        buttons=[[BACK, TODAY]] if app.profile else [[BACK]],
        title="Подробнее о Nutrium",
        sections=[
            (
                "Запись еды",
                (
                    f"{inputs} ИИ оценит калории, белки, жиры и углеводы. "
                    "При необходимости уточните состав и размер порции перед записью."
                ),
            ),
            (
                "Начальный расчёт",
                (
                    "По возрасту, полу, росту, весу и активности Nutrium оценивает, сколько калорий "
                    "в день нужно, чтобы вес оставался стабильным. Дневная цель зависит от того, "
                    "хотите ли вы снизить, сохранить или набрать вес. К ней Nutrium подбирает "
                    "количество белков, жиров и углеводов."
                ),
            ),
            (
                "Адаптация под вас",
                "Расход по анкете может отличаться от реального. Когда накопится достаточно "
                "данных, Nutrium сопоставит записанное питание с изменениями веса и уточнит "
                "оценку расхода. Если пора обновить цель, бот предложит её на проверку. "
                "Заданные вручную значения сохраняются.\n\n" + OBSERVATION_HINT,
            ),
        ],
        references=[
            (
                "Стартовый расход и активность",
                (
                    "Nutrium оценивает расход по уравнениям из норм потребления энергии "
                    "DRI 2023 с учётом обычной активности за неделю."
                ),
                [
                    (
                        "National Academies",
                        "https://www.nationalacademies.org/read/26818/chapter/9",
                    ),
                    (
                        "Health Canada · уравнения",
                        (
                            "https://www.canada.ca/en/health-canada/services/food-nutrition/"
                            "healthy-eating/dietary-reference-intakes/tables/equations-estimate-energy-requirement.html"
                        ),
                    ),
                ],
            ),
            (
                "Снижение и набор веса",
                (
                    "Исследования помогают выбрать умеренное снижение или повышение калорий "
                    "относительно расхода. Конкретные пределы задаёт Nutrium."
                ),
                [
                    ("Garthe и соавторы", "https://pubmed.ncbi.nlm.nih.gov/21558571/"),
                    ("Helms и соавторы", "https://doi.org/10.1186/s40798-023-00651-y"),
                ],
            ),
            (
                "Белки",
                (
                    "Nutrium учитывает массу тела и вид тренировок. Рекомендация для силовых "
                    "тренировок опирается на исследования потребления белка."
                ),
                [("Morton и соавторы", "https://pmc.ncbi.nlm.nih.gov/articles/PMC5867436/")],
            ),
            (
                "Жиры и углеводы",
                (
                    "Для автоматической цели Nutrium использует справочные диапазоны долей "
                    "дневных калорий из жиров и углеводов."
                ),
                [
                    (
                        "Health Canada · нормы DRI",
                        (
                            "https://www.canada.ca/en/health-canada/services/food-nutrition/"
                            "healthy-eating/dietary-reference-intakes/tables/reference-values-macronutrients.html"
                        ),
                    ),
                ],
            ),
            (
                "Оценка расхода по дневнику",
                (
                    "Исследования энергетического баланса объясняют связь питания и изменений "
                    "веса. Nutrium использует эту связь для оценки и проверяет, хватает ли записей."
                ),
                [
                    ("Hall и соавторы", "https://pmc.ncbi.nlm.nih.gov/articles/PMC3880593/"),
                    ("Sanghvi и соавторы", "https://pubmed.ncbi.nlm.nih.gov/26040640/"),
                ],
            ),
        ],
    )


def receipt_screen(app, result):
    rows = result.get("entries")
    if rows is None:
        rows = [
            {"kind": entry.kind, "data": entry.data, "date": app.owned(Day, entry.day).label}
            for key in result["ids"]
            if (entry := app.owned(Entry, key))
        ]
    labels = {row["date"] for row in rows if row.get("date")}
    if not labels:
        labels.add(app.owned(Day, result["day"]).label)
    multiple_dates = len(labels) > 1
    blocks = []
    for row in rows:
        label_date = row.get("date")
        if row["kind"] == "food":
            food = Food.from_snapshot(row["data"])
            label = food_name(food)
            values = food.actual().model_dump()
            body = (
                ""
                if app.neutral_diary
                else "\u00a0\u00a0\u00a0".join(
                    f"{format_number(value) if key == 'kcal' else decimal(round(value, 1))} {suffix}"
                    for (key, value), suffix in zip(values.items(), ("К", "Б", "Ж", "У"))
                )
            )
        elif app.can_weigh:
            name, unit = ("Вес", "кг") if row["kind"] == "weight" else ("Рост", "см")
            label = f"{name} · {decimal(row['data']['value'])} {unit}"
            body = ""
        else:
            continue
        if multiple_dates and label_date:
            label = f"{absolute_date(label_date, year=True)} · {label}"
        blocks.append((label, body))
    title = (
        "Записано"
        if multiple_dates
        else f"Записано · {absolute_date(next(iter(labels)), year=True)}"
    )
    if len(blocks) == 1:
        lead, body = blocks[0]
        return Screen(title=title, lead=lead, text=body)
    return Screen(title=title, sections=blocks)


def profile_field_screen(app, state):
    field = state["field"]
    labels = {
        "birth": ("Возраст", "Напишите ваш возраст"),
        "sex": ("Пол", "Укажите пол для расчёта потребности в калориях."),
        "height": ("Рост", "Напишите ваш рост"),
        "weight": ("Вес", "Напишите ваш вес"),
        "activity": ("Активность", "Как обычно проходит ваша неделя?"),
        "strength": ("Тренировки", "Какие тренировки обычно бывают за неделю?"),
        "goal": ("Цель", "Напишите, хотите ли вы снизить, сохранить или набрать вес."),
        "zone": ("Часовой пояс", "Напишите ваш город"),
        "risk": ("Особые обстоятельства", "Укажите обстоятельства, которые важно учесть."),
    }
    title, question = labels[field]
    proposed = state.get("proposed")
    profile = ProfileData.model_validate(proposed) if proposed else app.profile
    age = profile.age(app.today)
    current = {
        "birth": f"{age} {age_unit(age)}" if age is not None else "—",
        "sex": {"male": "мужской", "female": "женский"}.get(profile.sex, "—"),
        "height": f"{decimal(profile.height)} см" if profile.height else "—",
        "weight": f"{decimal(profile.weight)} кг" if profile.weight else "—",
        "activity": ACTIVITY.get(profile.activity, "—").lower(),
        "strength": training_summary(profile) or "нет тренировок",
        "goal": GOALS[profile.goal].lower(),
        "zone": next(
            (city.capitalize() for city, zone in CITIES.items() if zone == profile.zone),
            "Выбранный часовой пояс",
        ),
        "risk": {
            "pregnancy": "беременность",
            "lactation": "кормление грудью",
            "eating_disorder": "расстройство пищевого поведения",
            "other": "другие обстоятельства",
        }.get(profile.risk, "особых обстоятельств нет"),
    }[field]
    if proposed:
        lead = f"Ваш возраст — {current}" if field == "birth" else f"{title} · {current}"
        hint = (
            "Если значение неверное, напишите свой возраст ещё раз."
            if field == "birth"
            else "Если значение неверное, напишите его ещё раз."
        )
        return Screen(
            buttons=[[("Подтвердить", "profile_confirm")], [CANCEL]],
            emphasis=lead,
            hint=hint,
            styles={"profile_confirm": "success"},
        )
    choices = {
        "sex": [("Мужской", "profile_pick:мужской"), ("Женский", "profile_pick:женский")],
        "risk": [("Особых обстоятельств нет", "profile_pick:нет")],
        "goal": [
            ("Снизить вес", "profile_pick:похудеть"),
            ("Поддерживать", "profile_pick:поддерживать"),
            ("Набрать вес", "profile_pick:набрать"),
        ],
    }.get(field)
    example = {"birth": "24 года", "height": "180 см", "weight": "76,2 кг", "zone": "Москва"}.get(
        field
    )
    return Screen(
        buttons=[*([choices] if choices else []), [CANCEL]],
        title=title,
        emphasis=question,
        hint=f"Например, «{example}».\n\nСейчас · {current}" if example else f"Сейчас · {current}",
    )


def food_reply_screen(app, state):
    reply = state["reply"]
    if reply == "information":
        foods = [Food.from_snapshot(food) for food in state["foods"]]
        return Screen(
            buttons=[[TODAY]],
            title="Пищевая ценность",
            hint="Значения приблизительные и зависят от продукта и способа приготовления.",
            sections=[(food_name(food), nutrition(food.actual().model_dump())) for food in foods],
        )
    inputs = (
        "фото, тексту и голосовым сообщениям" if app.settings.voice_available else "фото и тексту"
    )
    title, text = {
        "unsupported": (
            "Запрос пока не поддерживается",
            (
                "Nutrium предназначен для учёта питания и помощи в достижении целей по весу и составу тела.\n\n"
                "Для доступа к функциям Nutrium воспользуйтесь меню."
            ),
        ),
        "ambiguous": (
            "Уточните запрос",
            "Хотите записать еду или узнать её пищевую ценность?\n\nНапример: «Съел 100 г гречки» или «Сколько калорий в 100 г гречки?»",
        ),
        "capabilities": (
            "Возможности Nutrium",
            (
                f"Распознаю еду по {inputs} и оцениваю калории, белки, жиры и углеводы.\n\n"
                "Адаптирую дневную норму калорий по записям питания и динамике веса. "
                "Веду историю питания и веса, показываю статистику."
            ),
        ),
        "method": (
            "Как рассчитывается дневная норма",
            (
                "Начальная оценка расхода основана на уравнениях DRI 2023 и учитывает возраст, пол, рост, вес и активность.\n\n"
                "Nutrium учитывает вашу цель и по мере накопления записей о питании и весе уточняет расход и предлагает обновить норму."
            ),
        ),
        "unavailable": (
            "Распознавание недоступно",
            "Попробуйте позже или запишите еду вручную через историю.",
        ),
        "error": ("Не удалось обработать запрос", state.get("text", "")),
    }[reply]
    choices = [[("Записать вручную", "form:manual_food")]] if state.get("manual") else []
    return Screen(
        text,
        [*choices, [TODAY]],
        title=title,
        styles={"form:manual_food": "primary"} if choices else {},
    )


def render_body(app, state):
    name = state["name"]
    if name == "onboard":
        return onboarding(app)
    if name in ("feedback_ack", "model_reply"):
        return Screen(state["text"])
    if name == "voice_status":
        return waiting_screen(state.get("context", "voice"))
    if name == "profile_field":
        return profile_field_screen(app, state)
    if name == "guide":
        return how_screen(app)
    if name == "receipt":
        return receipt_screen(app, state["result"])
    if name == "how":
        return how_screen(app)
    if name == "legal":
        return legal_screen(app)
    if name == "meal_saved":
        return Screen(
            f"{state['dish']} добавлен в сохранённые блюда.",
            [[TODAY, BACK]],
            title="Блюдо сохранено",
        )
    if name == "food_reply":
        return food_reply_screen(app, state)
    if name in ("profile", "onboard_edit"):
        field_labels = {
            "birth": "Возраст",
            "risk": "Особые обстоятельства",
            "sex": "Пол",
            "height": "Рост",
            "weight": "Вес",
            "activity": "Активность",
            "strength": "Тренировки",
            "goal": "Цель, вес и темп",
            "zone": "Часовой пояс",
        }
        answers = (
            app.profile.model_dump(mode="json")
            if name == "profile"
            else app.account.questionnaire or {}
        )
        fields = [
            (field_labels[key], f"ob_edit:{key}")
            for group in onboarding_groups(app, answers)
            for key in group
        ]
        buttons = [fields[i : i + 2] for i in range(0, len(fields), 2)]
        if name == "profile":
            buttons.append([("Заполнить анкету заново", "restart")])
        else:
            buttons.append([("К проверке ответов", "ob_review")])
            if app.profile:
                buttons.append([CANCEL])
        return Screen(
            "Выберите, что хотите изменить.",
            buttons,
            title="Профиль" if name == "profile" else "Изменение анкеты",
        )
    if name == "pilot_intro":
        return pilot_intro()
    if name == "weight_opt_in":
        buttons = [[("Да, выбрать время", "weight_opt:yes")], [("Нет, спасибо", "weight_opt:no")]]
        return Screen(
            "Nutrium будет напоминать о необходимости взвеситься и записать вес.",
            buttons,
            emphasis="Напоминать вам о взвешивании?",
            styles={"weight_opt:yes": "primary"},
        )
    if name == "start":
        return welcome_screen(app)
    if name == "access":
        return access_screen(app)
    if name == "delete":
        return Screen(
            "Доступ прекратится. Профиль, дневник, блюда, отчёты и отзывы будут удалены. "
            "Чтобы убрать сообщения Nutrium, удалите чат в Telegram.",
            [[("Удалить аккаунт", "delete_yes")], [CANCEL]],
            title="Удаление аккаунта",
            styles={"delete_yes": "danger"},
        )
    if name == "notice":
        return Screen(
            state["text"],
            [[("Открыть меню", "current")]],
            title="Nutrium",
            styles={"current": "primary"},
        )
    if name == "draft":
        return draft_screen(app, state)
    if name == "stats":
        return statistics(app)
    if name == "chart":
        from nutrium.charts import chart_screen

        result = chart_screen(app, state)
        if app.can_weigh and state["metric"] == "weight":
            result.buttons.insert(-1, [("Изменить записи веса", "measurements")])
        return result
    if name == "report":
        from nutrium.report_view import report_screen

        return report_screen(app, state["id"])
    if name == "today":
        return today_screen(app)
    if name in ("diary", "measurements"):
        return diary_screen(app, state)
    if name == "entry":
        return entry_screen(app, state)
    if name == "form":
        return form_screen(app, state)
    if name == "pick_day":
        return day_selection(app, state["matches"])
    if name == "meals":
        return meals_screen(app, state)
    if name == "meal":
        meal = app.owned(SavedMeal, state["id"])
        food = Food.from_snapshot(meal.data)
        return Screen(
            buttons=[[("Записать", "use_meal")], [BACK]],
            lead=food_name(food),
            **({} if app.neutral_diary else vars(nutrition(food.actual().model_dump()))),
            sections=[("Состав", "\n".join(portion_line(item) for item in food.ingredients))]
            if food.ingredients
            else [],
            styles={"use_meal": "primary"},
            secondary=[[("Изменить блюдо", "edit_meal"), ("Удалить блюдо", "remove_meal")]],
        )
    if name == "settings":
        return settings_screen(app)
    if name == "risk":
        situation = {
            "pregnancy": "беременность",
            "lactation": "грудное вскармливание",
            "eating_disorder": "расстройство пищевого поведения",
        }[state["risk"]]
        return Screen(
            f"Сейчас это относится к вам? Вы указали: {situation}. "
            "Если подтвердите, Nutrium изменит настройки персонализации.",
            [[("Подтвердить", "risk_yes")], [CANCEL]],
            title="Уточнение профиля",
            styles={"risk_yes": "success"},
        )
    if name == "clear":
        return Screen(
            "Будут удалены записи о еде и весе, отметки полноты дней, отчёты, "
            "расчёты по дневнику и черновики. Профиль, рост, сохранённые блюда, доступ, "
            "настройки и ручная цель сохранятся.",
            [[("Очистить дневник", "clear_yes")], [CANCEL]],
            title="Очистка дневника",
            styles={"clear_yes": "danger"},
        )
    if name == "schedule":
        return schedule_screen(app, state)
    if name == "reminders":
        return settings_screen(app)
    if name == "reminder":
        key = state["kind"]
        if key != "weight" or not app.can_weigh:
            raise RuleError("Напоминания недоступны с вашими настройками.")
        buttons = [[("Выбрать время", "form:reminder")]]
        if app.account.settings.get(key, {}).get("enabled"):
            buttons.append([("Выключить", "reminder_off")])
        return Screen(
            buttons=[*buttons, [BACK]],
            emphasis=reminder_time(app, key).capitalize(),
            hint="Если вес за день уже записан, напоминание не придёт.",
            title="Напоминания о взвешивании",
            styles={"form:reminder": "primary"},
        )
    if name == "feedback":
        return Screen(
            f"Расскажите, что произошло. Можно приложить фото или снимки экрана.\n\n{FEEDBACK_CONTEXT}\n\n"
            "Отзыв увидят участники пилота, у которых есть доступ к отзывам.",
            [[CANCEL]],
            title="Отзыв",
            subtitle=None,
        )
    if name == "feedback_review":
        return feedback_review_screen(app, state)
    if name in ("admin", "admin_limit", "owner"):
        from nutrium.beta import LIMITS, admin_allowed, admin_stats
        from nutrium.storage import effective_limit

        if not admin_allowed(app):
            return Screen(
                "Этот раздел доступен администраторам пилота.", [[TODAY]], title="Раздел недоступен"
            )
        if name == "admin":
            participants, foods, calls, cost, unknown = admin_stats(app)
            limits = [
                (key, f"{label} · {effective_limit(app.db, app.settings, setting)}")
                for key, (setting, label) in LIMITS.items()
            ]
            return Screen(
                f"Участников · {participants}\nЗаписей о питании · {foods}",
                [
                    [("Отзывы участников", "owner")],
                    *[[(label, f"limit:{key}")] for key, label in limits],
                    [BACK],
                ],
                title="Закрытый пилот",
                sections=[
                    (
                        "API за последние 7 дней",
                        f"Запросов · {calls}\nУчтённые расходы · {cost:.4f} ₽\nБез данных о стоимости · {unknown}".replace(
                            ".", ","
                        ),
                    )
                ],
            )
        if name == "admin_limit":
            setting, title = LIMITS[state["limit"]]
            value = effective_limit(app.db, app.settings, setting)
            return Screen(
                f"Сейчас · {value}\n\nВведите новый лимит целым числом или напишите «сбросить».",
                [[BACK]],
                title=title,
            )
        return owner_screen(app, state.get("id"), offset=state.get("offset", 0))
    if name == "pin_conflict":
        text = "Задано вручную · " + ", ".join(
            f"{LABELS[key]} {value}" for key, value in state["pins"].items()
        )
        if not state["options"]:
            text += "\nВернитесь к настройкам и измените значения."
        return Screen(
            text,
            [
                *[[(f"Рассчитать: {LABELS[key]}", f"drop_pin:{key}")] for key in state["options"]],
                [BACK],
            ],
            title="Ручные значения не сочетаются",
        )
    return Screen("Откройте экран «Сегодня», чтобы продолжить.", [[TODAY]], title="Nutrium")


def add_resumable(app, state, result):
    name = state["name"]
    eligible = name not in (
        "draft",
        "onboard",
        "onboard_edit",
        "form",
        "start",
        "delete",
        "feedback",
        "feedback_review",
        "clear",
        "access",
        "risk",
        "pick_day",
        "owner",
    )
    if not eligible or app.access() not in ("paid", "trial"):
        return
    interrupted = state.get("interrupted_draft")
    drafts = [
        draft
        for draft in app.open_drafts()
        if not draft.data.get("processing")
        and (
            draft.kind not in ("target", "settings")
            or (draft.id == interrupted and (draft.kind != "target" or app.mode != "tracker"))
        )
    ]
    if drafts and name in ("today", "notice", "report"):
        draft = next((draft for draft in drafts if draft.id == interrupted), drafts[0])
        action = f"draft:{draft.id}"
        result.buttons.insert(0, [("Вернуться к черновику", action)])
        result.styles.pop("diary", None)
        result.styles.pop("current", None)
        result.styles.pop("proposal", None)
        if not result.styles:
            result.styles[action] = "primary"
    else:
        action = None
    resumes = []
    remaining = [draft for draft in drafts if f"draft:{draft.id}" != action]
    for i, draft in enumerate(remaining[: 2 if action else 3], 1):
        callback = f"draft:{draft.id}"
        items = draft.data.get("items") or draft.data.get("old_items")
        label = (
            items[0]["name"]
            if items
            else {
                "food": "Запись еды",
                "measure": "Измерение",
                "move": "Перенос записи",
                "delete_entry": "Удаление записи",
            }.get(draft.kind, "Черновик записи")
        )
        resumes.append([item_button(f"Черновик · {label}", i, callback)])
    if name == "today" and app.account.questionnaire is not None:
        resumes.append([("Продолжить анкету", "onboard")])
    result.secondary.extend(resumes)


def render(app: Diary, data=None) -> Screen:
    from nutrium.beta import feedback_allowed

    state = data or app.presentation.screen or {"name": "today"}
    result = render_body(app, state)
    if result.temporary:
        if feedback_allowed(app):
            result.buttons.append([("🛠️ Отзыв о боте 🛠️", "feedback")])
        return result
    add_resumable(app, state, result)
    if feedback_allowed(app) and state["name"] not in (
        "receipt",
        "food_reply",
        "feedback_ack",
        "feedback",
        "feedback_review",
        "delete",
        "clear",
    ):
        result.secondary.append([("🛠️ Отзыв о боте 🛠️", "feedback")])
    if state.get("more"):
        result = Screen(
            buttons=[*result.secondary, [BACK, TODAY] if app.profile else [BACK]],
            title="Другие действия",
            subtitle=result.title,
        )
    elif result.secondary:
        navigation = {"back", "today", "cancel", "pause"}
        index = len(result.buttons)
        while index and all(action in navigation for _, action in result.buttons[index - 1]):
            index -= 1
        result.buttons[index:index] = result.secondary
    ordinary = {
        "access",
        "admin",
        "admin_limit",
        "chart",
        "clear",
        "delete",
        "diary",
        "entry",
        "feedback",
        "feedback_review",
        "form",
        "how",
        "legal",
        "meal",
        "meals",
        "measurements",
        "owner",
        "pick_day",
        "pin_conflict",
        "profile",
        "reminder",
        "reminders",
        "report",
        "risk",
        "schedule",
        "settings",
        "stats",
    }
    if (
        state["name"] in ordinary
        and not state.get("more")
        and (state["name"] != "access" or app.access() not in ("expired", "blocked"))
    ):
        actions = {action for row in result.buttons for _, action in row}
        if {"back", "today"} - actions:
            result.buttons = [
                [button for button in row if button[1] not in {"back", "today"}]
                for row in result.buttons
            ]
            result.buttons = [row for row in result.buttons if row]
            result.buttons.append([BACK, TODAY])
    result.error = state.get("error")
    notices = ["Экран устарел. Открыт текущий."] if state.get("stale") else []
    if state.get("notice"):
        notices.append(state["notice"])
    result.notice = "\n\n".join(notices) or None
    if not app.profile:
        result.buttons = [
            [button for button in row if button[1] != "today"] for row in result.buttons
        ]
        result.buttons = [row for row in result.buttons if row]
    return result


def owner_screen(app, key, *, offset=0):
    from nutrium.beta import feedback_rows

    rows = feedback_rows(app, key=key)
    if not key:
        offset = page_offset({"offset": offset}, len(rows), FEEDBACK_PAGE)
        zone = ZoneInfo(app.config_at(app.now).zone)
        buttons = [
            [
                (
                    f"{row.created.astimezone(zone):%d.%m %H:%M} · {row.data['text'][:32] or 'Фото'}",
                    f"feedback_item:{row.id}",
                )
            ]
            for row in rows[offset : offset + FEEDBACK_PAGE]
        ]
        buttons.extend(page_controls(offset, FEEDBACK_PAGE, len(rows), "feedback_page"))
        if rows:
            buttons.append([("Скачать последние отзывы", "feedback_export")])
        return Screen(
            "" if rows else "Отзывов пока нет.", [*buttons, [BACK]], title="Отзывы участников"
        )
    if not rows:
        raise RuleError("Отзыв недоступен.")
    row = rows[0]
    photos = row.data.get("photos", [])
    old_photo = (row.data.get("attachment") or {}).get("photo")
    if isinstance(old_photo, str) and not photos:
        photos = [old_photo]
    context = row.data.get("context")
    event_count = len(context.get("actions", [])) if isinstance(context, dict) else 0
    return Screen(
        row.data["text"]
        + (
            f"\n\nФото · {len(photos) + len(row.data.get('miniapp_images', []))}."
            f" Технических событий · {event_count}."
        ),
        [[("Скачать отзыв с фото", f"feedback_export:{row.id}")], [BACK]],
        title="Отзыв участника",
        photo_id=photos[0] if photos else None,
    )
