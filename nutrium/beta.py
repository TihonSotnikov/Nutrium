"""Closed-beta access, provider accounting and minimal diagnostics."""

from datetime import timedelta
from heapq import nlargest
from os import getenv

from sqlalchemy import case, func, select

from nutrium.domain import RuleError
from nutrium.storage import Account, Entry, ModelCost, PilotLimit, Record, effective_limit

LIMITS = {
    "food": ("food_quota", "Запросов с распознаванием на человека за окно лимита"),
    "account": ("provider_calls_per_account", "Запросов к API на человека за 24 часа"),
    "global": ("provider_calls_global", "Запросов к API на весь бот за 24 часа"),
}


def feedback_allowed(app):
    return app.settings.beta_tools and app.settings.pilot and app.access() != "blocked"


def admin_allowed(app):
    return feedback_allowed(app) and str(app.chat) in app.settings.administrator_ids


def admin_stats(app):
    require_admin(app)
    cutoff = app.now - timedelta(days=7)
    costs = app.db.scalars(select(ModelCost).where(ModelCost.created >= cutoff))
    known, unknown = [], 0
    for row in costs:
        value = row.data.get("cost_rub")
        if value is None:
            unknown += 1
        else:
            known.append(value)
    participants = app.db.scalar(select(func.count()).select_from(Account))
    foods = app.db.scalar(select(func.count()).select_from(Entry).where(Entry.kind == "food"))
    return participants, foods, len(known) + unknown, sum(known), unknown


def change_limit(app, key, raw):
    require_admin(app)
    name, _ = LIMITS[key]
    value = raw.strip().casefold()
    if value != "сбросить" and (not value.isdecimal() or len(value) > 6):
        raise RuleError("Введите целое число от 0 до 999999 или напишите «сбросить».")
    if app.db.bind.dialect.name == "postgresql":
        app.db.execute(select(func.pg_advisory_xact_lock(2, 0)))
    if value == "сбросить":
        if row := app.db.get(PilotLimit, name):
            app.db.delete(row)
    else:
        app.db.merge(PilotLimit(name=name, value=int(value)))


def require_admin(app):
    if not admin_allowed(app):
        raise RuleError("Раздел недоступен.")


def prepare_model_call(app, job, category, *, attempt=None, routing=None):
    available = (
        app.settings.recognition_available
        if category == "mini_food"
        else bool(app.settings.polza_key.get_secret_value())
    )
    if not available:
        # The integration returns a deterministic unavailable result without a billing attempt.
        return True
    db = app.db
    if db.bind.dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(2, 0)))
    since = app.now - timedelta(hours=24)
    counter = select(func.count()).select_from(ModelCost).where(ModelCost.created > since)
    if db.scalar(counter) >= effective_limit(db, app.settings, "provider_calls_global"):
        return False
    if db.scalar(counter.where(ModelCost.owner == app.owner)) >= effective_limit(
        db, app.settings, "provider_calls_per_account"
    ):
        return False
    attempt = job.attempts if attempt is None else attempt
    if db.get(ModelCost, (job.id, attempt)):
        return False
    db.add(
        ModelCost(
            task=job.id,
            attempt=attempt,
            owner=app.owner,
            created=app.now,
            data={"category": category, "result": "started", "cost_rub": None, **(routing or {})},
        )
    )
    return True


def record_model_result(db, job_id, attempt, result, now):
    row = db.get(ModelCost, (job_id, attempt))
    if result.metrics["result"] in ("disabled", "input_limit", "image_limit", "invalid_media"):
        if row:
            db.delete(row)
        return
    if row:
        row.data = {**row.data, **result.metrics}
    else:
        db.add(ModelCost(task=job_id, attempt=attempt, created=now, data=result.metrics))


def diagnostic_context(app, state):
    routine_delivery = (Record.data["type"].as_string() == "delivery") & (
        Record.data["result"].as_string() == "delivered"
    )
    recent = app.db.scalars(
        app.records("diagnostic")
        .where(Record.created >= app.now - timedelta(days=30))
        .order_by(Record.created.desc(), case((routine_delivery, 1), else_=0), Record.id.desc())
        .limit(10)
    ).all()
    calls = app.db.scalars(
        select(ModelCost)
        .where(
            ModelCost.owner == app.owner,
            ModelCost.created >= app.now - timedelta(days=30),
        )
        .order_by(ModelCost.created.desc(), ModelCost.task.desc())
        .limit(10)
    )
    actions = [row.data for row in recent]
    actions.extend(
        {
            "type": "provider",
            "time": row.created.isoformat(),
            "operation": row.task,
            "attempt": row.attempt,
            "category": row.data["category"],
            "result": row.data["result"],
        }
        for row in calls
    )
    def recent_first(event):
        routine = event["type"] == "delivery" and event["result"] == "delivered"
        return event["time"], not routine

    return {
        "screen": state["name"],
        "field": state.get("field"),
        "operation": state.get("id"),
        "error": bool(state.get("error")),
        "version": getenv("NUTRIUM_VERSION", "unversioned"),
        "actions": list(reversed(nlargest(10, actions, key=recent_first))),
    }


def feedback_rows(app, *, key=None):
    require_admin(app)
    query = (
        select(Record)
        .where(
            Record.kind == "feedback",
            (Record.data["audience"].as_string() == "beta") | (Record.owner == app.owner),
        )
        .order_by(Record.created.desc())
    )
    if key:
        query = query.where(Record.id == key)
    return app.db.scalars(query.limit(30)).all()
