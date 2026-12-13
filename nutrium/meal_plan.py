"""Shared meal assignment for diary entries and saved meals."""

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from nutrium.domain import RuleError

DEFAULT_PERIODS = (
    {"id": "breakfast", "name": "Завтрак", "start": 240, "share": 25},
    {"id": "lunch", "name": "Обед", "start": 690, "share": 35},
    {"id": "snack", "name": "Перекус", "start": 930, "share": 10},
    {"id": "dinner", "name": "Ужин", "start": 1050, "share": 30},
)
DEFAULT_IDS = frozenset(period["id"] for period in DEFAULT_PERIODS)


def meal_plan(settings):
    return settings.get("meal_plan", {"enabled": False, "periods": list(DEFAULT_PERIODS)})


def validate_meal_plan(raw):
    error = "Проверьте названия, время и доли приёмов пищи."
    if not isinstance(raw, dict) or type(raw.get("enabled")) is not bool:
        raise RuleError(error)
    periods = raw.get("periods")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 24:
        raise RuleError(error)
    clean = []
    for period in periods:
        if not isinstance(period, dict):
            raise RuleError(error)
        key, name, start, share = (period.get(k) for k in ("id", "name", "start", "share"))
        if (
            not isinstance(key, str)
            or not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 30
        ):
            raise RuleError(error)
        if key not in DEFAULT_IDS:
            try:
                key = str(UUID(key))
            except ValueError as exc:
                raise RuleError(error) from exc
        if type(start) is not int or not 0 <= start < 1440:
            raise RuleError(error)
        if type(share) is not int or not 0 <= share <= 100:
            raise RuleError(error)
        clean.append({"id": key, "name": name.strip(), "start": start, "share": share})
    if any(len({period[key] for period in clean}) != len(clean) for key in ("id", "start")):
        raise RuleError("У приёмов пищи должно быть разное время начала.")
    if sum(period["share"] for period in clean) != 100:
        raise RuleError("Сумма долей должна быть 100 %.")
    return {"enabled": raw["enabled"], "periods": sorted(clean, key=lambda period: period["start"])}


def period_at(periods, clock):
    hours, minutes = map(int, clock.split(":"))
    minute = hours * 60 + minutes
    return next((p for p in reversed(periods) if p["start"] <= minute), periods[-1])


def meal_assignment(app, key=None, *, started=None):
    plan = meal_plan(app.account.settings)
    if not plan["enabled"]:
        return None
    periods = sorted(plan["periods"], key=lambda period: period["start"])
    instant = datetime.fromisoformat(started) if started else app.now
    local = instant.astimezone(ZoneInfo(app.config_at(instant).zone))
    clock = local.strftime("%H:%M")
    if key is not None:
        period = next((period for period in periods if period["id"] == key), None)
        if period is None:
            raise RuleError("Приём пищи изменился. Выберите его снова.")
    else:
        period = period_at(periods, clock)
    return {"id": period["id"], "name": period["name"], "time": clock}
