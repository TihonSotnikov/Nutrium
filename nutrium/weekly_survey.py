"""Versioned seven-day pilot questionnaire and shared conditional contract."""

from datetime import time, timedelta
from zoneinfo import ZoneInfo

from nutrium.domain import RuleError, local_instant

VERSION = 2
SECTIONS = [
    "Опыт и первоначальная настройка",
    "Запись и распознавание еды",
    "Функции, навигация и понимание",
    "Техническая работа и оформление",
    "Польза, доверие и дальнейшее использование",
    "Предложения по улучшению",
]


def choices(spec):
    return [
        {"id": key, "label": label} for key, label in (s.split(":", 1) for s in spec.split("|"))
    ]


EASE = "very_easy:Очень легко|easy:Скорее легко|neutral:Ни легко, ни трудно|hard:Скорее трудно|very_hard:Очень трудно|unknown:Затрудняюсь ответить"
CLARITY = "very_clear:Полностью понятно|clear:Скорее понятно|neutral:Отчасти понятно|unclear:Скорее непонятно|very_unclear:Совсем непонятно|unknown:Затрудняюсь ответить"
FREQUENCY = "never:Никогда|rarely:Редко|sometimes:Иногда|often:Часто|almost_always:Почти каждый раз|unknown:Не могу оценить"
METHODS = "text:Текст|voice:Голос|photo:Фото блюда|label:Фото этикетки|barcode:Штрихкод|manual:Вручную|saved:Сохранённые блюда|recent:Последние блюда|none:Не пробовал(-а)"
RECOGNITION = ["text", "voice", "photo", "label", "barcode"]
FEATURES = "days:Дневник за другие дни|planning:Планирование еды|edit:Изменение и удаление записей|saved:Сохранённые блюда|recent:Последние блюда|meals:Приёмы пищи|weight:Запись веса|stats:Статистика|targets:Дневные цели|target_change:Объяснение или предложение изменения целей|notifications:Напоминания|reports:Отчёты|about:Подробнее о Nutrium"
DESIGNS = "A:Оформление A|B:Оформление B|C:Оформление C|D:Оформление D|unknown:Не помню"


def condition(field, *values, **extra):
    return dict(field=field, values=list(values), **extra)


def q(
    section,
    key,
    prompt,
    options="",
    *,
    kind="single",
    when=None,
    optional=False,
    detail=False,
    exclusive=(),
    limit=None,
    rows="",
    row_source=None,
    option_source=None,
    extra_options="",
):
    return {
        "section": section,
        "id": key,
        "prompt": prompt,
        "kind": kind,
        "options": choices(options) if options else [],
        "when": when or [],
        "optional": optional,
        "detail": detail,
        "exclusive": list(exclusive),
        "limit": limit,
        "rows": choices(rows) if rows else [],
        "row_source": row_source,
        "option_source": option_source,
        "extra_options": choices(extra_options) if extra_options else [],
    }


def one(field, *values, **extra):
    return [[condition(field, *values, **extra)]]


TRIED = one("methods", "text", "voice", "photo", "label", "barcode", "manual", "saved", "recent")
RECOG = one("methods", *RECOGNITION)
CORRECTION = one("correction_frequency", "less_half", "half", "more_half", "almost_always")
PROBLEMS = one(
    "incidents",
    "slow",
    "recognition",
    "camera",
    "voice",
    "keyboard",
    "navigation",
    "data",
    "crash",
    "other",
)

QUESTIONS = [
    q(
        0,
        "previous_tracking",
        "Вели ли вы дневник питания до Nutrium?",
        "regular:Регулярно|sometimes:Время от времени|stopped:Пробовал(-а), но перестал(-а)|never:Никогда",
    ),
    q(
        0,
        "intended_value",
        "Зачем вы начали пользоваться Nutrium?",
        "nutrition:Понять своё питание|macros:Следить за калориями и БЖУ|weight:Следить за весом|ai:Проверить удобство ИИ|testing:Помочь с тестированием|other:Другое",
        kind="multi",
        detail=True,
    ),
    q(
        0,
        "use_pattern",
        "Как часто за первую неделю вы открывали Nutrium?",
        "daily:Каждый или почти каждый день|several:Несколько дней|one_two:Один-два раза|setup:Только при первоначальной настройке|unknown:Не помню",
    ),
    q(0, "onboarding_ease", "Насколько легко было пройти первоначальную настройку?", EASE),
    q(
        0,
        "onboarding_friction",
        "Что при первоначальной настройке вызвало трудности?",
        "input:Ввод данных|goal:Выбор цели и срока|activity:Тренировки и активность|circumstances:Особые обстоятельства|targets:Итоговые цели|steps:Слишком много шагов|ui:Работа интерфейса|other:Другое|none:Ничего конкретного|unknown:Не помню",
        kind="multi",
        when=one("onboarding_ease", "neutral", "hard", "very_hard"),
        exclusive=("none", "unknown"),
        detail=True,
    ),
    q(
        1,
        "methods",
        "Какими способами вы пробовали записывать еду?",
        METHODS,
        kind="multi",
        exclusive=("none",),
    ),
    q(
        1,
        "preferred_method",
        "Каким из опробованных способов вам было удобнее всего записывать еду?",
        METHODS,
        when=one("methods", count=2),
        option_source="methods",
        extra_options="depends:Зависит от ситуации|none_preferred:Ни один|unknown:Затрудняюсь ответить",
        detail=True,
    ),
    q(1, "logging_ease", "Насколько легко было записывать еду в Nutrium?", EASE, when=TRIED),
    q(
        1,
        "missed_logging",
        "Как часто вы пропускали запись еды, которую хотели внести в дневник?",
        FREQUENCY + "|not_intended:Не собирался(-ась) записывать еду",
    ),
    q(
        1,
        "missed_reasons",
        "Почему вы пропускали такие записи?",
        "forgot:Забывал(-а)|time:Не хватало времени|situation:Неудобно в конкретной ситуации|quantity:Не знал(-а) количество еды|effort:Слишком много действий|recognition:Распознавание не справилось|error:Техническая ошибка|value:Не видел(-а) пользы|other:Другое",
        kind="multi",
        when=one("missed_logging", "rarely", "sometimes", "often", "almost_always"),
        detail=True,
    ),
    q(
        1,
        "quantity_confidence",
        "Как часто вы не знали, какое количество съеденной еды указать?",
        FREQUENCY,
        when=TRIED,
    ),
    q(
        1,
        "correction_frequency",
        "Как часто результат распознавания требовал исправления, по вашему мнению?",
        "never:Почти никогда|less_half:Реже чем в половине случаев|half:Примерно в половине случаев|more_half:Чаще чем в половине случаев|almost_always:Почти каждый раз|unknown:Не могу оценить|no_result:Не получил(-а) результата",
        when=RECOG,
    ),
    q(
        1,
        "recognition_errors",
        "Что именно в результатах распознавания было неверным?",
        "name:Название или состав|quantity:Количество|unit:Единицы измерения|nutrition:Калории или БЖУ|missing:Пропущенные продукты|extra:Лишние продукты|other:Другое|unknown:Не могу определить",
        kind="multi",
        when=CORRECTION,
        exclusive=("unknown",),
        detail=True,
    ),
    q(
        1,
        "correction_outcome",
        "Как обычно заканчивались ваши попытки исправить распознавание?",
        "first:Исправлял(-а) с первого раза|repeat:Исправлял(-а) после нескольких попыток|manual:Приходилось вводить вручную|wrong:Записывал(-а) несмотря на ошибку|abandoned:Отказывался(-ась) от записи|not_tried:Не пытался(-ась) исправлять|varied:По-разному",
        when=CORRECTION,
        detail=True,
    ),
    q(
        1,
        "recognition_wait",
        "Как часто ожидание распознавания заставляло вас прерывать запись или откладывать её?",
        FREQUENCY,
        when=RECOG,
    ),
    q(
        2,
        "feature_awareness",
        "Какими функциями Nutrium вы пользовались за первую неделю?",
        "used:Пользовался(-ась)|known:Знал(-а), но не пользовался(-ась)|unknown_feature:Не знал(-а) о функции|unknown:Не помню|unavailable:Функция была недоступна",
        kind="matrix",
        rows=FEATURES,
    ),
    q(
        2,
        "feature_ease",
        "Насколько легко было пользоваться этими функциями?",
        "easy:Легко|minor:Были небольшие трудности|major:Были серьёзные трудности|unknown:Затрудняюсь ответить",
        kind="matrix",
        rows=FEATURES,
        when=one("feature_awareness", "used", matrix=True),
        row_source={"field": "feature_awareness", "value": "used"},
        detail=True,
    ),
    q(
        2,
        "unused_reason",
        "Почему вы не пользовались известными вам функциями?",
        "unneeded:Не требовалась|purpose:Не понял(-а), зачем нужна|how:Не понял(-а), как воспользоваться|friction:Неудобно начинать|time:Не успел(-а)|other:Другое",
        kind="matrix",
        rows=FEATURES,
        when=one("feature_awareness", "known", matrix=True),
        row_source={"field": "feature_awareness", "value": "known"},
        limit=3,
        optional=True,
        detail=True,
    ),
    q(
        2,
        "findability",
        "Было ли действие, которое вы хотели выполнить, но не сразу нашли, где это сделать?",
        "no:Нет|found:Да, в итоге нашёл(-ла)|not_found:Да, так и не нашёл(-ла)|unknown:Не помню",
        detail=True,
    ),
    q(
        2,
        "goal_meaning",
        "Как вы понимаете, что означает ваша дневная цель по калориям?",
        "intake:Ориентир, сколько калорий получать с едой за день|expenditure:Количество калорий, которое мой организм расходует|logged:Количество калорий, которое я уже получил(-а)|unknown:Не знаю",
        when=one("feature_awareness", "used", row="targets"),
    ),
    q(
        2,
        "goal_change",
        "Насколько вам понятно, почему Nutrium может предложить изменить дневную цель?",
        CLARITY,
        when=one("feature_awareness", "used", row="target_change"),
    ),
    q(
        2,
        "chart_clarity",
        "Насколько легко было понять, что показывают графики статистики?",
        EASE,
        when=one("feature_awareness", "used", row="stats"),
        detail=True,
    ),
    q(
        2,
        "notification_value",
        "Насколько полезными для вас были обычные напоминания Nutrium?",
        "very_useful:Очень полезны|useful:Скорее полезны|neutral:Отчасти полезны|unhelpful:Скорее бесполезны|very_unhelpful:Совсем бесполезны|unknown:Не могу оценить",
        when=one("feature_awareness", "used", row="notifications"),
        detail=True,
    ),
    q(
        3,
        "incidents",
        "С какими техническими проблемами вы столкнулись?",
        "slow:Медленная работа|recognition:Ошибки отправки или распознавания|camera:Камера или фото|voice:Голос|keyboard:Клавиатура и ввод|navigation:Кнопки, свайпы или прокрутка|data:Пропавшие или дублированные записи|crash:Вылеты|other:Другое|none:Ничего|unknown:Не помню",
        kind="multi",
        exclusive=("none", "unknown"),
        detail=True,
    ),
    q(
        3,
        "android_camera",
        "Как работала камера при записи еды на Android?",
        "not_tried:Не пробовал(-а)|success:Удалось сделать и прикрепить фото без проблем|difficult:Удалось, но с трудностями|failed:Не удалось|unknown:Не помню",
        kind="matrix",
        rows="native:Системная камера телефона|embedded:Встроенная камера Nutrium",
        when=[
            [condition("_android", True), condition("methods", "photo", "label", "barcode")],
            [condition("_android", True), condition("incidents", "camera")],
        ],
        detail=True,
    ),
    q(
        3,
        "incident_impact",
        "Как самая серьёзная из этих проблем повлияла на ваше использование Nutrium?",
        "minor:Почти не мешала|retry:Пришлось повторить действие|workaround:Пришлось искать обходной путь|blocked:Не смог(-ла) выполнить действие|stopped:Перестал(-а) пользоваться",
        when=PROBLEMS,
    ),
    q(
        3,
        "incident_example",
        "Вспомните один самый неприятный случай. Что вы пытались сделать и что произошло?",
        kind="text",
        when=PROBLEMS,
        optional=True,
    ),
    q(
        3,
        "used_designs",
        "Какими вариантами оформления вы пользовались?",
        DESIGNS,
        kind="multi",
        exclusive=("unknown",),
    ),
    q(
        3,
        "design_usability",
        "Какой из опробованных вариантов вам было удобнее использовать?",
        DESIGNS,
        when=one("used_designs", count=2),
        option_source="used_designs",
        extra_options="equal:Одинаково удобно|insufficient:Недостаточно сравнил(-а)",
        detail=True,
    ),
    q(
        3,
        "visual_preference",
        "Расположите оформления от самого привлекательного до наименее привлекательного.",
        "A:Оформление A|B:Оформление B|C:Оформление C|D:Оформление D",
        kind="rank",
        detail=True,
    ),
    q(
        3,
        "visual_friction",
        "Что в интерфейсе было неудобно читать или нажимать?",
        "text:Мелкий текст|contrast:Контраст|buttons:Размеры кнопок|layout:Расположение элементов|animation:Анимации|other:Другое|none:Ничего",
        kind="multi",
        exclusive=("none",),
        detail=True,
    ),
    q(
        3,
        "telegram_entry",
        "Насколько удобно было открывать Nutrium через Telegram?",
        EASE,
        detail=True,
    ),
    q(
        4,
        "useful",
        "Что было для вас наиболее полезным в Nutrium?",
        "logging:Удобство записи еды|nutrition:Понимание питания|weight:Отслеживание веса|targets:Ориентир по калориям и БЖУ|stats:Статистика|time:Экономия времени|other:Другое|none:Пока ничего",
        kind="multi",
        exclusive=("none",),
        limit=3,
        detail=True,
    ),
    q(
        4,
        "trust",
        "Насколько вы доверяли результатам распознавания еды?",
        "very_high:Полностью доверял(-а)|high:Скорее доверял(-а)|neutral:Отчасти доверял(-а)|low:Скорее не доверял(-а)|very_low:Совсем не доверял(-а)|unknown:Не могу оценить",
        when=one(
            "correction_frequency",
            "never",
            "less_half",
            "half",
            "more_half",
            "almost_always",
            "unknown",
        ),
        detail=True,
    ),
    q(
        4,
        "pressure",
        "Как часто при использовании Nutrium вы испытывали неприятное напряжение из-за записей о питании, веса или дневных целей?",
        FREQUENCY + "|skip:Предпочитаю не отвечать",
        detail=True,
    ),
    q(
        4,
        "continued_use",
        "Если бы Nutrium оставался доступным на тех же условиях, стали бы вы продолжать им пользоваться?",
        "yes:Определённо да|probably_yes:Скорее да|unknown:Не уверен(-а)|probably_no:Скорее нет|no:Определённо нет",
        detail=True,
    ),
    q(
        4,
        "retention_barrier",
        "Что сильнее всего мешало вам регулярно пользоваться Nutrium?",
        "need:Не было потребности|forgot:Забывал(-а)|time:Не хватало времени|effort:Слишком много усилий|trust:Недоверие к расчётам|ui:Неудобный интерфейс|technical:Технические проблемы|pressure:Напряжение от ведения дневника|other:Другое|none:Ничего",
        kind="multi",
        limit=2,
        exclusive=("none",),
        detail=True,
    ),
    q(
        5,
        "improve_first",
        "Если бы мы могли исправить только одну вещь в Nutrium, что бы вы выбрали?",
        kind="text",
        optional=True,
    ),
    q(
        5,
        "missing",
        "Какого действия или функции вам не хватало при реальном использовании Nutrium?",
        kind="text",
        optional=True,
    ),
    q(5, "other", "Что ещё нам стоит знать о вашем опыте?", kind="text", optional=True),
]


def applicable(question, answers):
    def matches(test):
        value = answers.get(test["field"])
        if "row" in test:
            value = value.get(test["row"]) if isinstance(value, dict) else None
        if test.get("matrix"):
            value = list(value.values()) if isinstance(value, dict) else []
        if "count" in test:
            return isinstance(value, list) and len(value) >= test["count"]
        return (
            any(v in test["values"] for v in value)
            if isinstance(value, list)
            else value in test["values"]
        )

    return not question["when"] or any(
        all(matches(test) for test in group) for group in question["when"]
    )


def options_for(question, answers):
    source = question["option_source"]
    return [
        opt for opt in question["options"] if not source or opt["id"] in answers.get(source, [])
    ] + question["extra_options"]


def rows_for(question, answers):
    source = question["row_source"]
    values = answers.get(source["field"], {}) if source else {}
    return [
        row for row in question["rows"] if not source or values.get(row["id"]) == source["value"]
    ]


def validate_answers(raw, *, complete=False):
    if not isinstance(raw, dict) or raw.get("_version") != VERSION:
        raise RuleError("Обновите приложение, чтобы продолжить опрос.")
    section = raw.get("_section", 0)
    android = raw.get("_android", False)
    if type(section) is not int or not 0 <= section < len(SECTIONS) or type(android) is not bool:
        raise RuleError("Проверьте данные опроса.")
    result = {"_version": VERSION, "_section": section, "_android": android}
    # Validate draft types and static option/row IDs even for hidden branches.
    for question in QUESTIONS:
        key = question["id"]
        if key not in raw:
            continue
        value = raw[key]
        options = {o["id"] for o in question["options"] + question["extra_options"]}
        kind = question["kind"]
        valid = False
        if kind == "text":
            valid = isinstance(value, str) and len(value) <= 4000
        elif kind == "single":
            valid = isinstance(value, str) and value in options
        elif kind == "rank":
            valid = (
                isinstance(value, list)
                and all(isinstance(v, str) and v in options for v in value)
                and len(set(value)) == len(value)
            )
            valid = valid or value == ["unknown"]
        elif kind == "multi":
            valid = (
                isinstance(value, list)
                and all(isinstance(v, str) and v in options for v in value)
                and len(set(value)) == len(value)
                and (not question["limit"] or len(value) <= question["limit"])
                and not (len(value) > 1 and set(value) & set(question["exclusive"]))
            )
        elif kind == "matrix":
            row_ids = {row["id"] for row in question["rows"]}
            valid = (
                isinstance(value, dict)
                and all(
                    k in row_ids and isinstance(v, str) and v in options for k, v in value.items()
                )
                and (not question["limit"] or len(value) <= question["limit"])
            )
        if not valid:
            raise RuleError("Проверьте ответы на вопросы опроса.")
        result[key] = value
    details = raw.get("details", {})
    allowed = {q["id"] for q in QUESTIONS if q["detail"]}
    if not isinstance(details, dict) or any(
        k not in allowed or not isinstance(v, str) or len(v) > 1500 for k, v in details.items()
    ):
        raise RuleError("Проверьте дополнительные ответы.")
    result["details"] = details
    if not complete:
        return result
    # Walk in question order so a hidden stale parent cannot activate descendants.
    active = {k: v for k, v in result.items() if k.startswith("_")}
    active_details = {}
    for question in QUESTIONS:
        if not applicable(question, active):
            continue
        key = question["id"]
        value = result.get(key)
        if question["kind"] == "matrix":
            rows = {r["id"] for r in rows_for(question, active)}
            value = {k: v for k, v in (value or {}).items() if k in rows}
            if not question["optional"] and set(value) != rows:
                raise RuleError("Ответьте на обязательные вопросы.")
        elif question["kind"] == "rank":
            if value != ["unknown"] and (
                not isinstance(value, list) or set(value) != {o["id"] for o in question["options"]}
            ):
                raise RuleError("Расположите все оформления или выберите «Затрудняюсь ответить».")
        elif (
            question["kind"] == "single"
            and value not in {o["id"] for o in options_for(question, active)}
            or not question["optional"]
            and not value
        ):
            raise RuleError("Ответьте на обязательные вопросы.")
        if value is not None:
            active[key] = value
        if key in details:
            active_details[key] = details[key]
    return {**active, "details": active_details}


def enrollment(app):
    if (
        not app.settings.beta_tools
        or not app.settings.pilot
        or not app.profile
        or app.profile_review_required
        or app.access() not in ("paid", "trial")
    ):
        return None
    if app.record("mini_survey", "completed"):
        return None
    return app.record("mini_test", "enrolled")


def due_at(app):
    row = enrollment(app)
    return row.created + timedelta(hours=168) if row else None


def state(app):
    due = due_at(app)
    if due is None or app.now < due:
        return None
    draft = app.record("mini_survey", "draft_v2")
    return {
        "offer": True,
        "version": VERSION,
        "revision": draft.data.get("revision", 0) if draft else 0,
        "sections": SECTIONS,
        "questions": QUESTIONS,
        "draft": draft.data["answers"]
        if draft
        else {"_version": VERSION, "_section": 0, "_android": False, "details": {}},
        "started": bool(draft),
    }


def queue_reminder(app):
    """One initial notice, then at most one reminder per local date.

    Use durable markers even when Telegram delivery is uncertain; the next
    day's notification is independent. Never replay a backlog of old days.
    """
    if not app.settings.miniapp_url:
        return
    due = due_at(app)
    if due is None or app.now < due:
        return
    row = enrollment(app)
    zone = app.config_at(app.now).zone
    day = app.now.astimezone(ZoneInfo(zone)).date()
    tonight = local_instant(day, time(21), zone)
    initial = f"{row.id}:initial"
    daily = f"{row.id}:{day.isoformat()}"
    if not app.record("mini_survey_notice", initial):
        app.record("mini_survey_notice", initial, {"scheduled": app.now.isoformat()})
        if tonight <= app.now < tonight + timedelta(hours=1):
            app.record("mini_survey_notice", daily, {"scheduled": tonight.isoformat()})
        app.job(
            "mini_survey_notice",
            initial,
            {"initial": True, "enrollment": row.id, "scheduled": app.now.isoformat()},
        )
    elif tonight <= app.now < tonight + timedelta(hours=1) and not app.record(
        "mini_survey_notice", daily
    ):
        app.record("mini_survey_notice", daily, {"scheduled": tonight.isoformat()})
        app.job(
            "mini_survey_notice",
            daily,
            {
                "initial": False,
                "enrollment": row.id,
                "scheduled": tonight.isoformat(),
                "date": day.isoformat(),
            },
        )


def notice_current(app, job):
    row = enrollment(app)
    if (
        not row
        or row.id != job.data.get("enrollment")
        or app.now < row.created + timedelta(hours=168)
    ):
        return False
    if not job.data.get("initial"):
        zone = app.config_at(app.now).zone
        day = app.now.astimezone(ZoneInfo(zone)).date()
        tonight = local_instant(day, time(21), zone)
        return day.isoformat() == job.data.get("date") and tonight <= app.now < tonight + timedelta(
            hours=1
        )
    return True
