"""Deterministic parsers for explicit fields, commands, and manual entry."""

import re
from datetime import date, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nutrium.domain import METRICS, Food, Nutrition, ProfileData, RuleError

NUMBER = r"[0-9]+(?:[.,][0-9]+)?"
UNIT_RE = r"кг|грамм(?:а|ов)?|г|мл|порц(?:ия|ии|ий|\.)?"
UNIT_NAMES = {
    "г": "g",
    "грамм": "g",
    "грамма": "g",
    "граммов": "g",
    "мл": "ml",
    "порц": "serving",
    "порция": "serving",
    "порции": "serving",
    "порций": "serving",
    "порц.": "serving",
}
METRIC_NAMES = dict(zip(("ккал", "белки", "жиры", "углеводы"), METRICS))
WEEKDAYS = ["понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресень"]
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
CITY_FORMS = {
    "москве": "москва",
    "санкт-петербурге": "санкт-петербург",
    "новосибирске": "новосибирск",
    "екатеринбурге": "екатеринбург",
    "омске": "омск",
    "самаре": "самара",
    "томске": "томск",
}
CITIES = {
    "москва": "Europe/Moscow",
    "санкт-петербург": "Europe/Moscow",
    "новосибирск": "Asia/Novosibirsk",
    "омск": "Asia/Omsk",
    "томск": "Asia/Tomsk",
    "екатеринбург": "Asia/Yekaterinburg",
    "пермь": "Asia/Yekaterinburg",
    "самара": "Europe/Samara",
    "калининград": "Europe/Kaliningrad",
    "красноярск": "Asia/Krasnoyarsk",
    "иркутск": "Asia/Irkutsk",
    "якутск": "Asia/Yakutsk",
    "владивосток": "Asia/Vladivostok",
    "хабаровск": "Asia/Vladivostok",
    "минск": "Europe/Minsk",
    "алматы": "Asia/Almaty",
    "астана": "Asia/Almaty",
    "ереван": "Asia/Yerevan",
    "тбилиси": "Asia/Tbilisi",
    "дубай": "Asia/Dubai",
}


def number(value):
    return float(value.strip().replace(",", ".").replace("−", "-"))


def date_value(raw, today=None):
    raw = raw.strip().lower().rstrip(".!?")
    offsets = {"сегодня": 0, "вчера": 1, "позавчера": 2, "завтра": -1, "послезавтра": -2}
    if raw == "вчера" and today is None:
        return "yesterday"
    if raw in offsets and today is not None:
        return (today - timedelta(days=offsets[raw])).isoformat()
    if today is not None:
        if (
            match := re.fullmatch(r"(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4})(?:\s+года)?)?", raw)
        ) and match[2] in MONTHS:
            value = date(int(match[3] or today.year), MONTHS.index(match[2]) + 1, int(match[1]))
            if not match[3] and value > today:
                value = date(today.year - 1, value.month, value.day)
            return value.isoformat()
        for weekday, stem in enumerate(WEEKDAYS):
            if re.fullmatch(rf"(?:прошл[а-я]+\s+)?{stem}[а-я]*", raw):
                return (today - timedelta(days=(today.weekday() - weekday) % 7 or 7)).isoformat()
        if match := re.fullmatch(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?", raw):
            return date(
                int(match[3]) if match[3] else today.year, int(match[2]), int(match[1])
            ).isoformat()
    return date.fromisoformat(raw).isoformat()


def quantity(raw):
    match = re.fullmatch(rf"\s*({NUMBER})\s*({UNIT_RE})?\s*", raw.lower())
    if not match:
        raise RuleError("Введите количество, например 150 г.")
    amount, unit = number(match[1]), match[2]
    if unit == "кг":
        return amount * 1000, "g"
    return amount, UNIT_NAMES.get(unit)


def measure_input(raw, today=None):
    parts = [value.strip() for value in raw.split(";")]
    if (
        len(parts) == 1
        and not re.fullmatch(rf"{NUMBER}\s*(?:кг|см)?", raw.strip(), re.IGNORECASE)
        and (
            match := re.fullmatch(
                rf"({NUMBER})(?:\s*(?:кг|см))?\s+(?:за\s+)?(\S.*)", raw.strip(), re.IGNORECASE
            )
        )
    ):
        return number(match[1]), date_value(match[2], today)
    if len(parts) > 2:
        raise RuleError("Укажите измерение и при необходимости дату через точку с запятой.")
    return number(re.sub(r"\s*(кг|см)$", "", parts[0], flags=re.IGNORECASE)), (
        date_value(parts[1], today) if len(parts) == 2 else None
    )


def metric_input(raw, *, integer=False):
    values = {}
    for chunk in raw.lower().split(";"):
        label, value = (part.strip() for part in chunk.split("=", 1))
        if label not in METRIC_NAMES:
            raise RuleError("Укажите поле: ккал, белки, жиры или углеводы.")
        values[METRIC_NAMES[label]] = int(value) if integer else number(value)
    return values


def manual_food(raw):
    if raw.count(";") < 6:
        return natural_manual_food(raw)
    name, amount, unit, *values = [part.strip() for part in raw.split(";")]
    if len(values) not in (4, 5):
        raise RuleError(
            "Нужны название, количество, единица, калории и значения белков, жиров и углеводов."
        )
    size, units = quantity(f"{amount} {unit}")
    mass = number(values[4]) if len(values) == 5 else None
    return Food(
        name=name,
        amount=size,
        unit=units,
        basis_amount=size,
        basis_unit=units,
        serving_mass=mass,
        basis=Nutrition(**dict(zip(METRICS, map(number, values[:4])))),
    )


def natural_manual_food(raw):
    """Read explicitly labelled nutrition; return None when recognition is needed."""
    values = {}
    for aliases, field in zip(
        (r"ккал|калории", r"бел[оккиа]+|б", r"жир[ыа]?|ж", r"углевод[ыов]*|у"), METRICS
    ):
        match = re.search(rf"\b(?:{aliases})\s*[:=]?\s*({NUMBER})\b", raw, re.IGNORECASE)
        if not match and field == "kcal":
            match = re.search(rf"({NUMBER})\s*ккал\b", raw, re.IGNORECASE)
        if match:
            values[field] = number(match[1])
    if len(values) != 4:
        return None
    portion = re.search(rf"({NUMBER})\s*({UNIT_RE})\b", raw, re.IGNORECASE)
    if not portion:
        raise RuleError("Укажите, сколько съели, например 150 г.")
    name = raw[: portion.start()].strip(" ,;:—-")
    if not name:
        raise RuleError("Укажите название блюда перед количеством.")
    amount, unit = quantity(portion[0])
    basis = re.search(rf"\bна\s+({NUMBER})\s*({UNIT_RE})\b", raw[portion.end() :], re.IGNORECASE)
    basis_amount, basis_unit = quantity(f"{basis[1]} {basis[2]}") if basis else (amount, unit)
    return Food(
        name=name,
        amount=amount,
        unit=unit,
        basis_amount=basis_amount,
        basis_unit=basis_unit,
        basis=Nutrition(**values),
    )


def recipe_input(raw):
    name, cooked, serving, *values = [part.strip() for part in raw.split(";")]
    if len(values) not in (4, 5):
        raise RuleError("Введите калории, белки, жиры и углеводы и при необходимости число порций.")
    yield_grams, usual = number(cooked), number(serving)
    if yield_grams <= 0 or not 0 < usual <= yield_grams:
        raise RuleError("Вес порции должен быть больше нуля и не превышать вес блюда.")
    servings = number(values[4]) if len(values) == 5 else None
    if servings is not None and not 0 < servings <= 100_000:
        raise RuleError("Проверьте число порций.")
    portion = Food(
        name=name,
        amount=usual,
        unit="g",
        basis_amount=100,
        basis_unit="g",
        basis=Nutrition(**dict(zip(METRICS, map(number, values[:4])))).scaled(100 / yield_grams),
        serving_mass=usual,
    )
    return portion, {
        "cooked_yield": yield_grams,
        "servings": servings,
        "nutrition_total": portion.basis.scaled(yield_grams / 100).model_dump(),
    }


def parse_clock(value):
    value = value.strip().lower()
    if match := re.search(r"\b(\d{1,2}):(\d{2})\b", value):
        try:
            instant = time(hour=int(match[1]), minute=int(match[2]))
        except ValueError as error:
            raise RuleError("Проверьте время, например 19:30.") from error
        return instant.hour, instant.minute
    words = [
        "ноль",
        "один",
        "два",
        "три",
        "четыре",
        "пять",
        "шесть",
        "семь",
        "восемь",
        "девять",
        "десять",
        "одиннадцать",
        "двенадцать",
    ]
    explicit = re.search(
        rf"\b(?:в\s+)?(\d{{1,2}}|{'|'.join(words)})\s+(утра|дня|вечера|ночи)\b", value
    )
    if explicit:
        hour = int(explicit[1]) if explicit[1].isdigit() else words.index(explicit[1])
        if 1 <= hour <= 12:
            return hour % 12 + (12 if explicit[2] in ("дня", "вечера") else 0), 0
    if "утром" in value or "каждое утро" in value:
        return 8, 0
    if "вечером" in value or "каждый вечер" in value:
        return 19, 0
    raise RuleError("Укажите время, например «в семь вечера» или «19:30».")


def parse_zone(value):
    value = value.strip().rstrip(".!")
    city = re.sub(r"^(?:я\s+)?(?:живу\s+)?(?:в\s+)?г(?:ород)?\.?\s+", "", value.casefold())
    city = CITY_FORMS.get(city, city)
    value = CITIES.get(city, CITIES.get(value.casefold(), value))
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise RuleError("Укажите ваш город, например Новосибирск.") from error
    return value


TRAINING_FIELDS = {
    "strength",
    "strength_sessions",
    "endurance",
    "training_kind",
    "training_label",
    "training_sessions",
    "training_minutes",
    "training_intensity",
}
ROUTINE_FIELDS = TRAINING_FIELDS | {
    "activity",
    "activity_source",
    "activity_summary",
    "daily_movement",
    "daily_steps",
    "walking_minutes_week",
    "walking_intensity",
}
ACTIVITY_CHOICES = {
    "низкая": "inactive",
    "невысокая": "low",
    "умеренная": "active",
    "высокая": "very",
}
TRAINING_WORDS = {
    "strength": (
        r"силов\w*|тяжелая атлетика|подтягива\w* (?:с (?:дополнительным |собственным )?весом|с отягощени\w*)"
        r"|приседа\w* со штангой|жим (?:штанги|гантел\w*)|упражнени\w* с резинк\w*"
    ),
    "running": r"бег(?:аю|ом|а|у)?\b|пробеж\w*",
    "cycling": r"велосипед\w*|велотрен\w*|велоспорт\w*",
    "swimming": r"плав\w*|бассейн\w*",
    "other": r"тренир\w*|трениров\w*|занят\w* спортом|скалолаз\w*|танц\w*",
    "endurance": r"кардио\w*|выносливост\w*",
}
WEEK_COUNTS = {
    "один": 1,
    "одна": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "дважды": 2,
    "трижды": 3,
}
COUNT = rf"(?:[0-9]{{1,2}}|{'|'.join(WEEK_COUNTS)})"


def weekly_count(clause):
    range_count = rf"{COUNT}\s*(?:[-–—]|или)\s*"
    if re.search(rf"\b{range_count}{COUNT}\b", clause):
        return None
    match = re.search(
        rf"\b({COUNT})\s+(?:(?:раз\w*|(?:силов\w*\s+)?трениров\w*)\s+)?в\s+недел\w*",
        clause,
    )
    if not match:
        return None
    value = match[1]
    return int(value) if value.isdecimal() else WEEK_COUNTS[value]


def minutes_per_session(clause):
    if re.search(r"\bпо (?:полтора часа|часа полтора)", clause):
        return 90
    if re.search(r"\bпо часу", clause):
        return 60
    match = re.search(rf"\bпо\s+({NUMBER})\s*(час|мин)", clause)
    if not match:
        return None
    minutes = round(number(match[1]) * (60 if match[2] == "час" else 1))
    return minutes if 0 < minutes <= 600 else None


def effort(clause):
    for pattern, level in (
        (r"интенсивн", "vigorous"),
        (r"умеренн|бодр|быстр|энергичн", "moderate"),
        (r"легк|медлен|спокойн", "light"),
    ):
        if re.search(pattern, clause):
            return level
    return None


def training_details(lower, *, direct):
    no_training = r"\b(?:не тренируюсь|без тренировок|тренировок нет|не занимаюсь спортом)\b"
    no_strength = (
        r"\b(?:без силов\w*(?: трениров\w*)?|силов\w*(?: трениров\w*)? нет"
        r"|не (?:делаю|выполняю|занимаюсь) силов\w*(?: трениров\w*)?)\b"
    )
    absence = bool(re.search(no_training, lower))
    details = {}
    if re.search(no_strength, lower):
        details.update(strength=False, strength_sessions=0)
        lower = re.sub(no_strength, "", lower)
    lower = re.sub(no_training, "", lower)
    if direct:
        if lower.strip() in ("нет", "не занимаюсь", "нет силовых"):
            return {"strength": False, "strength_sessions": 0}
        if match := re.fullmatch(rf"({COUNT})(?:\s+раз\w*(?: в неделю)?)?", lower.strip()):
            value = int(match[1]) if match[1].isdecimal() else WEEK_COUNTS[match[1]]
            if value <= 21:
                details.update(strength=bool(value), strength_sessions=value)
            return details
    records = []
    named_activities = set()
    adjacent_training = False
    for clause in re.split(
        r"(?<!\d)[.,]|[.,](?!\d)|[;!?\n]|\bно\b|\bа также\b"
        r"|\s+и\s+(?=(?:силов\w*|бегаю|тренируюсь|плаваю|работаю|езжу|учусь|хожу)\b)",
        lower,
    ):
        clause = clause.strip()
        types = [kind for kind, pattern in TRAINING_WORDS.items() if re.search(pattern, clause)]
        names = {
            name
            for pattern, name in ((r"скалолаз\w*", "скалолазание"), (r"танц\w*", "танцы"))
            if re.search(pattern, clause)
        }
        named_activities.update(names)
        if len(types) > 1 and "other" in types and not names:
            types.remove("other")
        if not types:
            if adjacent_training and re.match(r"^(?:по\s|их\s|довольно\s)", clause):
                kinds, sessions, minutes, intensity = records[-1]
                if (
                    count := re.fullmatch(rf"их (?:ровно )?({COUNT})", clause)
                ) and sessions is None:
                    sessions = int(count[1]) if count[1].isdecimal() else WEEK_COUNTS[count[1]]
                records[-1] = (
                    kinds,
                    sessions if sessions is None or sessions <= 21 else None,
                    minutes or minutes_per_session(clause),
                    intensity or effort(clause),
                )
            elif clause:
                adjacent_training = False
            continue
        adjacent_training = True
        sessions = weekly_count(clause)
        if sessions is None and re.search(r"\b(?:ежедневно|каждый день)\b", clause):
            sessions = 7
        if sessions is not None and sessions > 21:
            sessions = None
        records.append((types, sessions, minutes_per_session(clause), effort(clause)))
    kinds = {kind for types, _, _, _ in records for kind in types}
    # A generic mention of training does not establish a second distinct discipline.
    if kinds - {"other"} and not named_activities:
        kinds.discard("other")
        # A generic statement can carry the workload for a later specific description.
        specific = [row for row in records if row[0] != ["other"]]
        if any(any(value is not None for value in row[1:]) for row in specific):
            records = specific
    if not kinds:
        if absence:
            return {
                "training_sessions": 0,
                "strength_sessions": 0,
                "strength": False,
                "endurance": False,
            }
        return details
    details["training_kind"] = next(iter(kinds)) if len(kinds) == 1 else "mixed"
    if named_activities or len(kinds) > 1:
        labels = named_activities | {
            name
            for kind, name in (
                ("running", "бег"),
                ("cycling", "велосипед"),
                ("swimming", "плавание"),
                ("endurance", "кардио"),
            )
            if kind in kinds
        }
        if labels:
            details["training_label"] = ", ".join(sorted(labels))
    if "strength" in kinds:
        details["strength"] = True
        resistance = {
            sessions
            for types, sessions, _, _ in records
            if types == ["strength"] and sessions is not None
        }
        if len(resistance) == 1:
            details["strength_sessions"] = resistance.pop()
    if kinds & {"running", "cycling", "swimming", "endurance"}:
        details["endurance"] = True
    # Keep an explicit schedule when it describes a workout with multiple components.
    # Distinct schedules can be combined only when each has an explicit frequency.
    scheduled = [row for row in records if row[1] is not None]
    separate = (
        len(kinds) > 1
        and len(scheduled) > 1
        and all(len(row[0]) == 1 for row in scheduled)
        and len({row[0][0] for row in scheduled}) == len(scheduled)
        and all(row[1] > 0 for row in scheduled)
        and sum(row[1] for row in scheduled) <= 21
    )
    if separate:
        total = sum(row[1] for row in scheduled)
        details["training_sessions"] = total
        if all(row[2] is not None for row in scheduled):
            details["training_minutes"] = round(sum(row[1] * row[2] for row in scheduled) / total)
    else:
        for key, index in (("training_sessions", 1), ("training_minutes", 2)):
            values = {row[index] for row in records if row[index] is not None}
            if len(values) == 1:
                details[key] = values.pop()
    levels = {row[3] for row in records if row[3] is not None}
    if len(levels) == 1:
        details["training_intensity"] = levels.pop()
    return details


def normalize_activity(values):
    """Reconcile the shared local/model contract without inventing missing workload."""
    if values.get("training_sessions") == 0:
        values.update(
            strength=False,
            strength_sessions=0,
            endurance=False,
            training_kind=None,
            training_label=None,
            training_minutes=None,
            training_intensity=None,
        )
    elif values.get("strength_sessions") == 0:
        values["strength"] = False
        if values.get("training_kind") == "strength":
            values["training_kind"] = None
            values["training_sessions"] = None
            values["training_minutes"] = None
            values["training_intensity"] = None
    elif values.get("training_kind") == "strength":
        values["strength"] = True
        count = values.get("strength_sessions")
        if count is None:
            count = values.get("training_sessions")
        if count is not None:
            values.update(strength_sessions=count, training_sessions=count)
    elif values.get("strength_sessions"):
        values["strength"] = True
        if (
            values.get("training_sessions") is not None
            and values["training_sessions"] < values["strength_sessions"]
        ):
            values["training_sessions"] = None
    return values


def classify_routine(values):
    """Conservative fallback for an incomplete narrative. All inferred categories are estimates."""
    movement = values.get("daily_movement")
    walk = values.get("walking_minutes_week") or 0
    weekly = (values.get("training_sessions") or 0) * (values.get("training_minutes") or 0)
    walking = walk if values.get("walking_intensity") in ("moderate", "vigorous") else walk / 2
    workouts = weekly * {"light": 0.5, "vigorous": 1.5}.get(values.get("training_intensity"), 1)
    # The reported walk can include a workout. Use the larger signal unless distinct by definition.
    extra = max(walking, workouts)
    if movement == "physical_work":
        return "very" if extra >= 420 else "active"
    if movement == "on_feet":
        return "active" if extra >= 210 else "low"
    if extra >= 150:
        return "low"
    if movement == "mostly_sitting" or extra:
        return "inactive"
    return None


def typical_activity(raw):
    lower = raw.casefold().replace("ё", "е").strip()
    if lower in ACTIVITY_CHOICES:
        return {"activity": ACTIVITY_CHOICES[lower], "activity_source": "chosen"}
    details = training_details(lower, direct=False)
    for pattern, movement in (
        (
            r"тяжел\w* физическ\w* работ|физическ\w* работ\w* (?:весь день|каждый день)",
            "physical_work",
        ),
        (r"(?:весь день|большую часть дня) на ногах|работ\w* на ногах", "on_feet"),
        (
            r"сидяч|за компьют|за ноутбук|работаю сидя|в основном сижу|большую часть дня сижу",
            "mostly_sitting",
        ),
    ):
        if re.search(pattern, lower):
            details["daily_movement"] = movement
            break
    match = re.search(
        rf"\b({NUMBER}|\d{{1,3}}[ \u00a0]\d{{3}})\s*(тыс\.?\s*)?шаг\w*"
        r"\s*(?:в (?:среднем|день|сутки)|ежедневно|каждый день)",
        lower,
    )
    if not match:
        match = re.search(
            rf"(?:в среднем|ежедневно|каждый день)\s+({NUMBER}|\d{{1,3}}[ \u00a0]\d{{3}})"
            r"\s*(тыс\.?\s*)?шаг\w*",
            lower,
        )
    if match:
        steps = round(number(re.sub(r"\s", "", match[1])) * (1000 if match[2] else 1))
        if 0 <= steps <= 100_000:
            details["daily_steps"] = steps
    walking = []
    for clause in re.split(r"[;!?\n]|(?<!\d)[.,]|[.,](?!\d)", lower):
        if not re.search(r"пешком|ходьб\w*|прогул\w*|гуля\w*|хожу|быстр\w* шагом", clause):
            continue
        duration = re.search(rf"\b({NUMBER})\s*(минут\w*|час\w*)", clause)
        weekly = re.search(r"\b(?:в неделю|за неделю)\b", clause)
        daily = re.search(r"\b(?:в день|ежедневно|каждый день)\b", clause)
        if (
            duration
            and (weekly or daily)
            and not re.search(r"[-–—]|или|автобус|метро|бег|велосипед", clause)
        ):
            minutes = number(duration[1]) * (60 if duration[2].startswith("час") else 1)
            frequency = weekly_count(clause) if weekly and not daily else None
            days = 7 if daily else frequency if frequency is not None else 1
            walking.append((round(minutes * days), effort(clause)))
    if len(walking) == 1 and walking[0][0] <= 7 * 24 * 60:
        details["walking_minutes_week"], details["walking_intensity"] = walking[0]
    if activity := classify_routine(details):
        details.update(activity=activity, activity_source="inferred")
    if details:
        details["activity_summary"] = raw[:400]
    return normalize_activity(details)


def questionnaire_input(raw, field, today):
    lower = raw.lower().replace("−", "-").strip().rstrip(".!?")
    values = {}
    birth = re.search(r"\b([0-9]{4}-[0-9]{2}-[0-9]{2})\b", lower)
    if birth and (field == "birth" or "родил" in lower):
        value = date.fromisoformat(birth[1])
        if value > today or today.year - value.year > 125:
            raise RuleError("Проверьте дату рождения.")
        values.update(birth=value.isoformat(), age_years=None, age_as_of=None)
    else:
        age = re.search(r"\b(?:мне|возраст)\s*[:=]?\s*(\d{1,3})(?:\s*(?:лет|год(?:а)?))?\b", lower)
        if not age and field == "birth":
            age = re.match(r"^(\d{1,3})(?:\s*(?:лет|год(?:а)?)\b|$)", lower)
        if age:
            if not 1 <= int(age[1]) <= 125:
                raise RuleError("Проверьте возраст.")
            values.update(birth=None, age_years=int(age[1]), age_as_of=today.isoformat())
    if (field in ("birth", "sex") or lower.startswith(("я ", "пол "))) and (
        match := re.search(r"\b(?:мужчина|мужской|женщина|женский)\b", lower)
    ):
        values["sex"] = "male" if match[0].startswith("муж") else "female"
    for key, caption, unit in (("height", "рост", "см"), ("weight", "вес", "кг")):
        match = re.search(rf"\b{caption}\s*[:=]?\s*({NUMBER})(?:\s*{unit})?\b", lower)
        if not match and field in ("height", "weight", "birth", "sex"):
            match = re.search(rf"({NUMBER})\s*{unit}\b", lower)
        if match:
            values[key] = number(match[1])
    if field in ("height", "weight") and not values and re.fullmatch(NUMBER, lower):
        values[field] = number(lower)
    if field == "zone" or lower in CITIES:
        try:
            values["zone"] = parse_zone(raw)
        except RuleError:
            pass  # The model may resolve a city from a longer answer.
    if field == "activity":
        values.update(typical_activity(raw))
    elif field == "strength":
        if re.fullmatch(r"да[.!]?", lower):
            values["strength"] = True
        elif re.fullmatch(r"нет[.!]?", lower):
            values.update(strength=False, strength_sessions=0)
        values.update(normalize_activity(training_details(lower.replace("ё", "е"), direct=True)))
    if field == "goal" or re.search(r"\b(?:моя цель|хочу)\b", lower):
        for word, goal in (
            ("снижен", "lose"),
            ("похуд", "lose"),
            ("набор", "gain"),
            ("набрат", "gain"),
            ("поддерж", "maintain"),
            ("сохран", "maintain"),
        ):
            if word in lower:
                values["goal"] = goal
                break
        if match := re.search(rf"(?:цель|до|весить)\s+({NUMBER})\s*кг", lower):
            values["goal_weight"] = number(match[1])
        if match := re.search(rf"темп\s+([+-]?{NUMBER})", lower):
            values["pace"] = number(match[1])
    if field == "risk":
        if lower in ("нет", "ничего", "ничего из перечисленного", "всё в порядке"):
            values["risk"] = None
        elif risk := self_risk(raw):
            values["risk"] = risk
        elif re.search(r"\b(?:диабет|тяжёлое заболевание|врач назначил диету)\b", lower):
            values["risk"] = "other"
    return values


def validate_questionnaire(values, today):
    fields = {key: value for key, value in values.items() if key in ProfileData.model_fields}
    ProfileData.model_validate(fields)
    if fields.get("birth") and date.fromisoformat(str(fields["birth"])) > today:
        raise RuleError("Проверьте дату рождения.")
    return values


def explicit_weight(raw):
    match = re.match(
        rf"^\s*(?:запиши\s+)?(?:мой\s+)?(?:вес\s*[:=]?\s*|вешу\s+)({NUMBER})(?:\s*кг\b)?(?=$|[\s,.;!?])",
        raw,
        re.IGNORECASE,
    )
    if not match:
        return None
    remainder = raw[match.end() :].strip(" ,.;")
    if re.match(r"(?:г|грамм[а-я]*|мл|см)\b", remainder, re.IGNORECASE):
        return None
    remainder = remainder.removeprefix("и ")
    weekday = "|".join(WEEKDAYS)
    if explicit := re.match(
        rf"^(?:(?:за|в|на)\s+)?(позавчера|вчера|сегодня|\d{{4}}-\d{{2}}-\d{{2}}|"
        rf"\d{{1,2}}[./]\d{{1,2}}(?:[./]\d{{4}})?|(?:прошл[а-я]+\s+)?(?:{weekday})[а-я]*)\b",
        remainder,
        re.IGNORECASE,
    ):
        rest = remainder[explicit.end() :].strip(" ,.;").removeprefix("и ")
        day = "yesterday" if explicit[1].casefold() == "вчера" else explicit[1]
        return number(match[1]), day, rest
    return number(match[1]), None, remainder


def is_question(raw):
    return bool(
        re.search(
            r"^\s*(?:сколько|почему|откуда|можно ли|что будет|что если|как (?!вчера\b)|посоветуй|подскажи|зачем)\b|\?",
            raw,
            re.IGNORECASE,
        )
    )


def self_risk(raw):
    text = raw.strip().lower().rstrip(".!")
    for risk, phrases in {
        "pregnancy": {
            "я беременна",
            "я сейчас беременна",
            "подтверждаю, что я беременна",
            "у меня беременность",
        },
        "lactation": {
            "я кормлю грудью",
            "я кормлю ребёнка грудью",
            "я кормлю ребенка грудью",
            "подтверждаю, что я кормлю грудью",
        },
        "eating_disorder": {
            "у меня расстройство пищевого поведения",
            "у меня рпп",
            "мне диагностировали рпп",
        },
        "other": {
            "у меня диабет",
            "врач назначил мне лечебную диету",
            "мне назначили лечебную диету",
        },
    }.items():
        if text in phrases:
            return risk
    return None


def uncertain_self_risk(raw):
    lower = raw.lower().strip()
    if lower.startswith(("если ", "что если ", "а если ", "представим, что ")):
        return None
    if re.search(
        r"\b(?:я\s+(?:возможно\s+)?беременна|у меня\s+(?:может быть\s+)?беременность)\b", lower
    ):
        return "pregnancy"
    if re.search(r"\bя\s+(?:возможно\s+)?кормлю грудью\b", lower):
        return "lactation"
    if re.search(r"\bу меня\s+(?:может быть\s+)?(?:рпп|расстройство пищевого поведения)\b", lower):
        return "eating_disorder"
    return None
