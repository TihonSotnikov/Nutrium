"""Read models for nutrition statistics, independent of presentation."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from nutrium.domain import METRICS, DailyFact, RuleError, boundary, diary_label
from nutrium.storage import Day, Entry, Record, TargetVersion, TimeSetting

MEASUREMENTS = ("weight", "height")


@dataclass(frozen=True)
class Point:
    day: str
    date: str
    start: datetime
    actual: dict[str, float | None]
    target: dict[str, float] | None
    estimate: float | None
    completeness: str
    comparable: bool
    closed: bool
    intraday: dict | None = None


def intraday_values(app, entries, start, end, zone):
    """Group known recording times into local clock-hour slots from the diary boundary."""
    local = start.astimezone(zone)
    minute = local.hour * 60 + local.minute
    buckets = {}
    for entry in entries:
        if entry.kind not in ("food", "weight"):
            continue
        slot = None
        if start <= entry.confirmed < end:
            stamp = entry.confirmed.astimezone(zone)
            slot = ((stamp.hour * 60 + stamp.minute - minute) % 1440) // 60
        buckets.setdefault(slot, []).append(entry)

    def values(rows):
        actual = (
            app.food_total(rows).model_dump()
            if any(row.kind == "food" for row in rows)
            else dict.fromkeys(METRICS)
        )
        return actual | {
            "weight": next((row.data["value"] for row in rows if row.kind == "weight"), None)
        }

    untimed = buckets.pop(None, [])
    return {
        "start_minute": minute,
        "hours": {slot: values(rows) for slot, rows in buckets.items()},
        "untimed": values(untimed),
    }


def history_series(
    app, *, period: int = 30, lookback: int = 0, minimum: int = 0, intraday: bool = False
) -> list[Point]:
    """Read observed and historical target values on the same stable day timeline."""
    app.require_diary()
    if app.neutral_diary:
        raise RuleError("Статистика недоступна с вашими настройками.")
    if not 0 <= period <= 366 or not 0 <= lookback <= 30 or not 0 <= minimum <= 366:
        raise RuleError("Выберите период до года или всю историю.")
    current = app.day_at(app.now)
    if period:
        remaining = period + lookback - 1
        lower = datetime(1970, 1, 2, tzinfo=UTC)
    else:
        first = app.db.scalar(
            select(func.min(Day.start))
            .join(Entry, Entry.day == Day.id)
            .where(Day.owner == app.owner, Entry.owner == app.owner)
        )
        explicit = app.db.scalar(
            select(func.min(Day.start)).where(Day.owner == app.owner, Day.status.is_not(None))
        )
        dates_with_facts = [app.account.created]
        for date in (first, explicit):
            if date:
                dates_with_facts.append(date if date.tzinfo else date.replace(tzinfo=UTC))
        lower = min(dates_with_facts)
        # Keep the initial full chart window even for newly onboarded users.
        # Older actual history remains available to horizontal panning.
        remaining = minimum + lookback - 1 if minimum else None

    configs = app.db.scalars(
        select(TimeSetting).where(TimeSetting.owner == app.owner).order_by(TimeSetting.effective)
    ).all()
    effective = [config.effective for config in configs]
    dates = [(current.start, current.label)]
    while not period or remaining is None or remaining > 0:
        instant = dates[-1][0] - timedelta(microseconds=1)
        if instant < datetime(1970, 1, 2, tzinfo=UTC):
            break
        if instant < lower and (remaining is None or remaining <= 0):
            break
        config = configs[bisect_right(effective, instant) - 1]
        label = diary_label(instant, config.minute, config.zone)
        start = max(config.effective, boundary(label, config.minute, config.zone))
        dates.append((start, label.isoformat()))
        if remaining is not None:
            remaining -= 1
    dates.reverse()
    days = app.db.scalars(
        select(Day).where(
            Day.owner == app.owner, Day.start >= dates[0][0], Day.start <= current.start
        )
    ).all()
    by_start = {day.start: day for day in days}
    groups = app.entries_for_days(days)
    activations = app.db.scalars(
        app.records("target_activation").order_by(Record.created, Record.key)
    ).all()
    activated = [row.created for row in activations]
    unknown_targets = {
        activations[index].data.get("target")
        for (start, _), (end, _) in pairwise(dates)
        if (start not in by_start or not by_start[start].closed)
        and (index := bisect_left(activated, end) - 1) >= 0
    }
    targets = (
        {
            row.id: app.target_values(row)
            for row in app.db.scalars(
                select(TargetVersion).where(
                    TargetVersion.owner == app.owner, TargetVersion.id.in_(unknown_targets - {None})
                )
            )
        }
        if unknown_targets - {None}
        else {}
    )
    estimates = {
        row.data["end"]: row.data["estimate"]
        for row in app.db.scalars(app.records("check").order_by(Record.created))
        if "estimate" in row.data and not row.data.get("invalidated")
    }
    mode = app.mode
    points = []
    current_end = app.end_of(current) if intraday else None
    for i, (start, label) in enumerate(dates):
        day = by_start.get(start)
        entries = groups[day.id] if day else []
        recorded = any(entry.kind == "food" for entry in entries)
        actual = {key: None for key in METRICS}
        if recorded or day and day.status == "complete":
            actual.update(app.food_total(entries).model_dump())
        actual.update({key: None for key in MEASUREMENTS})
        for entry in entries:
            if entry.kind in MEASUREMENTS:
                actual[entry.kind] = entry.data["value"]
        status = (day.status if day else None) or ("recorded" if recorded else "missing")
        if start == current.start:
            target = app.target_values(app.target())
        elif day and day.closed:
            target = day.historical_target
        else:
            index = bisect_left(activated, dates[i + 1][0]) - 1
            target = targets.get(activations[index].data.get("target")) if index >= 0 else None
        if mode == "tracker":
            target = None
        if target:
            target = {key: target[key] for key in METRICS}
        day_id = day.id if day else start.isoformat()
        # Eligibility depends on the intake values already loaded above, not on
        # the diary-day duration. Avoid per-day time-setting and entry queries.
        comparable = bool(
            target
            and start != current.start
            and day
            and DailyFact(
                0,
                actual["kcal"] if actual["kcal"] is not None else 0,
                recorded,
                day.status,
                (day.historical_target or {}).get("kcal"),
                actual["weight"],
            ).eligible
        )
        points.append(
            Point(
                day_id,
                label,
                start,
                actual,
                target,
                estimates.get(day_id) if mode != "tracker" else None,
                status,
                comparable,
                start != current.start,
                intraday_values(
                    app,
                    entries,
                    start,
                    dates[i + 1][0] if i + 1 < len(dates) else current_end,
                    ZoneInfo(configs[bisect_right(effective, start) - 1].zone),
                )
                if intraday
                else None,
            )
        )
    return points


def energy_status(app):
    app.require_diary()
    obs = app.account.observation
    latest_report = app.db.scalar(
        app.records("report")
        .where(Record.data["delivered"].as_boolean().is_(True))
        .order_by(Record.created.desc())
        .limit(1)
    )
    published = app.published_observation()
    return {
        "initial": obs.get("initial"),
        "estimate": published.data["estimate"] if published else None,
        "published": published,
        "check": app.db.get(Record, obs["last"]) if obs.get("last") else None,
        "report": latest_report,
        "target": app.target(),
        "goal_reached": app.goal_reached(),
    }
