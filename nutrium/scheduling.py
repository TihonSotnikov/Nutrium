"""Diary close, scheduling, retention, and immutable report facts."""

from collections import Counter
from datetime import datetime, time, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update

from nutrium.application import Diary
from nutrium.domain import METRICS, RuleError, local_instant
from nutrium.storage import Account, Day, Draft, Entry, Job, Record

DAY = timedelta(days=1)


def next_report(app, *, as_of=None):
    schedule = app.account.settings.get("report", {})
    period = schedule.get("period", 0)
    if (
        not period
        or not app.profile
        or app.mode == "tracker"
        or not app.weight_recording
        or app.age_review_pending
    ):
        return None
    since = datetime.fromisoformat(schedule["since"])
    previous_end = datetime.fromisoformat(schedule["after"]) if schedule.get("after") else since
    threshold_start = max(since, previous_end)
    first_day = app.day_at(threshold_start)
    first_full = first_day.start if first_day.start == threshold_start else app.end_of(first_day)
    cursor = app.day_at(first_full)
    for _ in range(period):
        cursor = app.day_at(app.end_of(cursor))
    threshold = cursor.start
    now = as_of or app.now
    config = app.config_at(max(threshold, now))
    zone = ZoneInfo(config.zone)
    wall = time(schedule["hour"], schedule["minute"])
    local = threshold.astimezone(zone).date()
    local += timedelta(days=(schedule["weekday"] - local.weekday()) % 7)
    first = local_instant(local, wall, config.zone)
    if first < threshold:
        local += timedelta(days=7)
        first = local_instant(local, wall, config.zone)
    age = (now.astimezone(zone).date() - local).days
    if age > 0:
        local += timedelta(days=(age // period) * period)
    instant = local_instant(local, wall, config.zone)
    if instant < now:
        instant = local_instant(local + timedelta(days=period), wall, config.zone)
    future_config = app.config_at(instant)
    if future_config.id != config.id:
        # The local recurrence follows the configuration in force at delivery.
        return next_report(app, as_of=max(now, future_config.effective))
    return instant


def snapshot(app, due, period):
    history = app.completed(period + max(period, 6), at=due)
    days = history[-period:]
    batches = app.entries_for_days(history)
    weights_with_context = [
        next((entry.data["value"] for entry in batches[day.id] if entry.kind == "weight"), None)
        for day in history
    ]
    chart_weights = []
    for index in range(len(history) - len(days), len(history)):
        window = [
            value
            for value in weights_with_context[max(0, index - 6) : index + 1]
            if value is not None
        ]
        chart_weights.append(
            (
                history[index].label,
                weights_with_context[index],
                mean(window) if len(window) >= 3 else None,
            )
        )
    logged, compared, weights = [], [], []
    coverage, complete, paired = [], [], []
    incomplete, unknown = 0, 0
    foods = Counter()
    for day in days:
        entries = batches[day.id]
        recorded = any(e.kind == "food" for e in entries)
        status = day.status or ("unconfirmed" if recorded else "missing")
        coverage.append({"date": day.label, "status": status})
        if any(e.kind == "food" for e in entries) or day.status == "complete":
            actual = app.food_total(entries).model_dump()
            logged.append(actual)
            coverage[-1]["zero"] = actual["kcal"] == 0
            if status == "complete":
                complete.append(actual)
                if day.historical_target:
                    paired.append((actual, day.historical_target))
            foods.update(e.data["name"] for e in entries if e.kind == "food")
            flagged = day.status is None and actual["kcal"] == 0
            incomplete += day.status == "incomplete"
            unknown += flagged
            if day.historical_target and app.build_fact(day, entries, 0).eligible:
                compared.append({key: actual[key] - day.historical_target[key] for key in METRICS})
        weights.extend((day.label, e.data["value"]) for e in entries if e.kind == "weight")
    previous_weights = [
        value for value in weights_with_context[-2 * period : -period] if value is not None
    ]
    current_weights = [value for _, value in weights]
    # First-to-last is an observed difference, not a smoothed trend. Require
    # three measurements in each period before comparing their averages.
    weight_summary = {
        "count": len(current_weights),
        "average": mean(current_weights) if current_weights else None,
        "change": current_weights[-1] - current_weights[0] if len(current_weights) >= 2 else None,
        "previous_count": len(previous_weights),
        "previous_average": mean(previous_weights) if len(previous_weights) >= 3 else None,
        "average_change": mean(current_weights) - mean(previous_weights)
        if len(current_weights) >= 3 and len(previous_weights) >= 3
        else None,
    }
    nutrition_summary = {
        "complete_count": len(complete),
        "paired_count": len(paired),
        "complete_average": {key: mean(day[key] for day in complete) for key in METRICS}
        if complete
        else None,
        "actual": {key: mean(actual[key] for actual, _ in paired) for key in METRICS}
        if paired
        else None,
        "target": {key: mean(target[key] for _, target in paired) for key in METRICS}
        if paired
        else None,
    }
    obs = app.account.observation
    latest = app.db.get(Record, obs["last"]) if obs.get("last") else None
    published = app.published_observation()
    return {
        "start": days[0].label,
        "end": days[-1].label,
        "period": period,
        "coverage": coverage,
        "nutrition_summary": nutrition_summary,
        "weight_summary": weight_summary,
        "logged": len(logged),
        "compared": len(compared),
        "incomplete": incomplete,
        "unknown": unknown,
        "frequent_foods": [[name, count] for name, count in foods.most_common(3)],
        "food_names": len(foods),
        "can_suggest": app.personal_guidance,
        "weight": weights,
        "weight_chart": chart_weights,
        "average": {key: mean(day[key] for day in logged) for key in METRICS} if logged else None,
        "difference": {key: mean(day[key] for day in compared) for key in METRICS}
        if compared
        else None,
        "estimate": published.data["estimate"] if published else None,
        "initial": obs.get("initial"),
        "check_date": latest.data.get("end_label") if latest else None,
        "reason": latest.data.get("reason") if latest else None,
        "method": latest.data.get("method") if latest else obs.get("version"),
        "active_target": app.target_values(app.target()),
        "delivered": False,
    }


def report_insights(data):
    """Offer only conclusions supported by the same immutable report facts."""
    options = {}
    if data["logged"] < data["period"]:
        options["food_coverage"] = (
            f"За {data['period'] - data['logged']} дн. записей о питании нет. "
            "Они не входят в среднее."
        )
    if 0 < len(data["weight"]) < 3:
        options["weight_coverage"] = "Пока измерений мало для вывода о динамике веса."
    if data["compared"]:
        missed_protein = (
            data.get("can_suggest")
            and data["compared"] >= max(4, data["period"] // 2)
            and data["difference"]["protein"] <= -15
        )
        options["target_comparison"] = (
            "В сопоставимых записях белка в среднем меньше дневной цели. "
            "Если хотите приблизиться к ней, попробуйте добавить к привычному блюду "
            "подходящий источник белка, например бобовые, рыбу или йогурт."
            if missed_protein
            else "Сравнение учитывает цель, которая действовала в каждый день."
        )
    return options


def report_has_data(data):
    return bool(data["logged"] or data["weight"])


def report_source(row):
    return row.data.get("source") or (
        "automatic" if row.data.get("delivery") or row.data.get("delivered") else "manual"
    )


def report_for_date(app, end, source="manual"):
    return next(
        (
            row
            for row in app.db.scalars(app.records("report"))
            if row.data.get("end") == end and report_source(row) == source
        ),
        None,
    )


def report_status(app, period=7):
    app.require_personal()
    if not app.weight_recording or app.age_review_pending:
        return "disabled"
    from nutrium.analytics import history_series

    # The status check must not create or close historical diary days.
    points = history_series(app, period=period + 1)[:-1]
    if points and report_for_date(app, points[-1].date):
        return "duplicate"
    return (
        "available"
        if any(
            point.actual["kcal"] is not None or point.actual["weight"] is not None
            for point in points
        )
        else "insufficient"
    )


def request_report(app, period=7):
    """An immutable on-demand view, one per account and report end date."""
    app.require_personal()
    if not app.weight_recording:
        raise RuleError("Отчёты недоступны, пока запись веса отключена.")
    if app.age_review_pending:
        raise RuleError("Сначала проверьте настройки расчёта в профиле.")
    if not 1 <= period <= 90:
        raise RuleError("Выберите период от 1 до 90 дней.")
    data = snapshot(app, app.now, period)
    if report_for_date(app, data["end"]):
        raise RuleError("За эту дату уже сформирован отчёт.")
    if not report_has_data(data):
        raise RuleError("Данных пока недостаточно для отчёта.")
    return app.record("report", f"manual:{data['end']}", {**data, "source": "manual"})


def weight_gap(app):
    """Return the uninterrupted gap identity only when adaptive weighing is applicable."""
    if (
        not app.can_weigh
        or not app.account.settings.get("weight_gap", True)
        or app.adaptive_profile() is None
    ):
        return None
    last = app.db.execute(
        select(Entry.id, Entry.version, Day.start)
        .join(Day, Entry.day == Day.id)
        .where(Entry.owner == app.owner, Entry.kind == "weight", Day.start <= app.now)
        .order_by(Day.start.desc())
        .limit(1)
    ).first()
    current = app.day_at(app.now)
    if last is None:
        return None
    prior = current
    for _ in range(3):
        prior = app.adjacent(prior, -1)
    if last.start > prior.start:
        return None
    return f"{last.id}:{last.version}"


def queue_due(app):
    if not app.profile or app.access() not in ("trial", "paid"):
        return
    from nutrium.weekly_survey import queue_reminder

    if app.profile_review_required:
        app.deactivate_personal()
        return
    queue_reminder(app)
    if app.age_review_pending:
        app.clear_active_target()
    current = app.day_at(app.now)
    previous = app.adjacent(current, -1)
    app.close_day(previous)
    restored = app.account.settings.get("_recovered_at")
    recovered_at = datetime.fromisoformat(restored) if restored else None
    recovery_day = recovered_at is not None and current.start <= recovered_at
    if app.mode != "tracker":
        if not recovery_day and (app.daily_check() or app.goal_reached()):
            proposal = app.proposal()
            if proposal and proposal.data.get("proposal"):
                cutoff = app.now - timedelta(days=7)
                recent = app.db.scalar(
                    app.records("proposal_notice").where(Record.created > cutoff).limit(1)
                )
                if not recent:
                    # The same kcal can be supported again by a newer qualified check.
                    # An old invalidated draft must not suppress that notice indefinitely.
                    key = proposal.id
                    if not app.record("proposal_notice", key):
                        app.record("proposal_notice", key, {"draft": proposal.id})
                        app.job("proposal", proposal.id, {"draft": proposal.id, "personal": True})
        lookback = app.now - DAY + timedelta(microseconds=1)
        if recovered_at:
            lookback = max(lookback, recovered_at + timedelta(microseconds=1))
        due = next_report(app, as_of=lookback)
        if due and due <= app.now:
            day = app.day_at(due)
            period = app.account.settings["report"]["period"]
            key = f"{period}:{app.adjacent(day, -1).id}"
            if not app.record("report_period", key):
                data = snapshot(app, due, period)
                app.record("report_period", key, {"due": due.isoformat()})
                if report_has_data(data) and not report_for_date(app, data["end"], "automatic"):
                    report = app.record(
                        "report",
                        f"automatic:{data['end']}",
                        {**data, "source": "automatic", "delivery": "queued"},
                    )
                    app.job(
                        "report",
                        key,
                        {
                            "id": report.id,
                            "scheduled": due.isoformat(),
                            "clock": app.config_at(due).id,
                            "personal": True,
                        },
                    )
                config = app.account.settings["report"]
                app.account.settings = {
                    **app.account.settings,
                    "report": {**config, "last": day.start.isoformat()},
                }
    info = app.account.settings.get("weight", {})
    if app.settings.miniapp_url and (gap := weight_gap(app)):
        config = app.config_at(app.now)
        local_day = app.now.astimezone(ZoneInfo(config.zone)).date()
        due = local_instant(local_day, time(12), config.zone)
        if (
            current.start <= due <= app.now < due + timedelta(hours=1)
            and not (info.get("enabled") and local_day.weekday() in info.get("weekdays", range(7)))
            and (not recovered_at or due > recovered_at)
            and not app.record("weight_gap_notice", gap)
        ):
            app.record("weight_gap_notice", gap, {"due": due.isoformat()})
            app.job(
                "reminder",
                f"weight_gap:{gap}",
                {
                    "kind": "weight_gap",
                    "gap": gap,
                    "day": current.id,
                    "scheduled": due.isoformat(),
                    "clock": config.id,
                },
            )
    if not info.get("enabled") or not getattr(app, "can_weigh", True):
        return
    config = app.config_at(app.now)
    zone = ZoneInfo(config.zone)
    local_day = app.now.astimezone(zone).date()
    if local_day.weekday() not in info.get("weekdays", range(7)):
        return
    due = local_instant(local_day, time(info["hour"], info["minute"]), config.zone)
    key = f"weight:{current.id}"
    if not (current.start <= due <= app.now < due + timedelta(hours=1)):
        return
    if recovered_at and due <= recovered_at:
        return
    if due < datetime.fromisoformat(info["since"]) or app.record("reminder_period", key):
        return
    app.record("reminder_period", key, {"due": due.isoformat()})
    if not any(entry.kind == "weight" for entry in app.entries(current)):
        app.job(
            "reminder",
            key,
            {
                "kind": "weight",
                "day": current.id,
                "scheduled": due.isoformat(),
                "clock": config.id,
            },
        )


def sweep(factory, settings, now, *, open_diary=Diary.open):
    with factory() as db:
        owners = db.scalars(select(Account.id)).all()
    for owner in owners:
        with factory.begin() as db:
            app = open_diary(db, settings, owner, now)
            if app is None:
                continue
            app.open_drafts()
            queue_due(app)
    with factory.begin() as db:
        for kind, days in (
            ("diagnostic", 30),
            ("admin_failure", 1),
            ("admin_grant", 2),
            ("pilot_open_day", 8),
            ("feedback", 30),
            ("mini_diagnostic", 1),
            ("mini_receipt", 30),
            ("mini_batch", 1),
            ("mini_source", 1),
            ("notification", 30),
            ("source_batch", 2),
            ("event", 30),
            ("quota", 30),
        ):
            db.execute(
                delete(Record).where(Record.kind == kind, Record.created <= now - days * DAY)
            )
        # Keep the first invitation marker for the lifetime of the enrollment.
        # Daily markers only suppress duplicates within recent local dates.
        db.execute(
            delete(Record).where(
                Record.kind == "mini_survey_notice",
                ~Record.key.endswith(":initial"),
                Record.created <= now - 30 * DAY,
            )
        )
        db.execute(delete(Draft).where(Draft.state != "open", Draft.updated <= now - DAY))
        db.execute(
            delete(Job).where(
                Job.status.in_(("done", "uncertain", "canceled", "failed", "recovered")),
                Job.due <= now - 14 * DAY,
            )
        )
        db.execute(delete(Draft).where(Draft.updated <= now - 2 * DAY))
        db.execute(
            update(Job)
            .where(
                Job.status.in_(("canceled", "failed", "uncertain", "done", "recovered")),
                Job.created <= now - DAY,
            )
            .values(data={})
        )
        from nutrium.storage import ModelCost

        db.execute(delete(ModelCost).where(ModelCost.created <= now - 90 * DAY))
