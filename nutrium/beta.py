"""Provider-attempt accounting and rolling pilot limits."""

from datetime import timedelta

from sqlalchemy import func, select

from nutrium.storage import ModelCost, effective_limit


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
