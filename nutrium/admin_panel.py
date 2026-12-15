"""Telegram-ID-gated pilot administration; never return credentials or diary contents."""

import hashlib
import math
from collections import defaultdict
from datetime import UTC, timedelta
from statistics import median
from threading import Lock
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select

from nutrium.config import telegram_id
from nutrium.domain import RuleError
from nutrium.pilot_access import add_tester, admitted_ids
from nutrium.storage import (
    Account,
    Entry,
    ModelCost,
    ProviderBalanceRecord,
    Record,
    TelegramSession,
)
from nutrium.weekly_survey import QUESTIONS, SECTIONS, VERSION

_balance_cache = {}
_balance_lock = Lock()


def available(app):
    return (
        app.settings.pilot
        and app.settings.beta_tools
        and app.identity is not None
        and app.chat in app.settings.administrator_ids
    )


def require(app):
    if not available(app):
        raise RuleError("Админ-панель недоступна.")


def open_event(app):
    if not app.settings.pilot or not app.settings.beta_tools:
        return {"ok": True}
    row = app.record("pilot_open", "last", {})
    row.created = app.now
    # Keep one UTC daily record, no detailed event stream or content.
    app.record("pilot_open_day", app.now.date().isoformat(), {})
    return {"ok": True}


def number(v):
    return v if type(v) in (float, int) and math.isfinite(v) and v >= 0 else None


def summarize(rows):
    reported = estimated = unknown = estimated_count = failed = pending = 0
    latency = []
    for row in rows:
        d = row.data
        cost = number(d.get("cost_rub"))
        estimate = number(d.get("estimated_cost_rub"))
        if cost is not None:
            reported += cost
        else:
            unknown += 1
            if estimate is not None:
                estimated += estimate
                estimated_count += 1
        status = d.get("result")
        if status == "started":
            pending += 1
        elif status not in ("ok", "success"):
            failed += 1
        if (ms := number(d.get("ms"))) is not None:
            latency.append(ms)
    return {
        "reported": reported,
        "estimated": estimated,
        "unknown": unknown,
        "estimated_count": estimated_count,
        "calls": len(rows),
        "failed": failed,
        "pending": pending,
        "median_ms": median(latency) if latency else None,
    }


def provider(row):
    value = row.data.get("provider")
    # Before routing all provider requests went through Polza.
    return value if isinstance(value, str) and len(value) <= 32 else "polza"


def provider_breakdown(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[provider(row)].append(row)
    return {key: summarize(values) for key, values in groups.items()}


def expenses(app):
    zone = app.config_at(app.now).zone if app.profile else "UTC"
    tz = ZoneInfo(zone)
    cutoff = app.now - timedelta(days=90)
    earliest_account = app.db.scalar(select(func.min(Account.created)))
    earliest_cost = app.db.scalar(select(func.min(ModelCost.created)))
    earliest = min((v for v in (earliest_account, earliest_cost) if v is not None), default=app.now)
    cutoff = max(cutoff, earliest)
    rows = app.db.scalars(
        select(ModelCost).where(ModelCost.created >= cutoff).order_by(ModelCost.created)
    ).all()
    # Aggregate by local date and hour, not a diary boundary. The first
    # retention day is explicitly partial; no points outside coverage.
    buckets = defaultdict(list)
    for row in rows:
        local = row.created.astimezone(tz)
        buckets[(local.date().isoformat(), local.hour, provider(row))].append(row)
    return {
        "zone": zone,
        "from_date": cutoff.astimezone(tz).date().isoformat(),
        "today": app.now.astimezone(tz).date().isoformat(),
        "cutoff": cutoff.isoformat(),
        "buckets": [
            dict(date=date, hour=hour, provider=key, **summarize(values))
            for (date, hour, key), values in buckets.items()
        ],
        "providers": sorted({"polza", "nodul", "routerai"} | {provider(r) for r in rows}),
    }


def period_rows(app, data):
    zone = app.config_at(app.now).zone if app.profile else "UTC"
    tz = ZoneInfo(zone)
    today = app.now.astimezone(tz).date().isoformat()
    start, end = data.get("start", "0001-01-01"), data.get("end", today)
    from datetime import date

    try:
        start, end = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError) as error:
        raise RuleError("Проверьте период.") from error
    if start > end:
        raise RuleError("Проверьте период.")
    rows = app.db.scalars(
        select(ModelCost).where(ModelCost.created >= app.now - timedelta(days=90))
    ).all()
    return [r for r in rows if start <= r.created.astimezone(tz).date() <= end]


def registered_testers(app):
    allowed = admitted_ids(app.db, app.settings)
    return list(
        app.db.execute(
            select(Account, TelegramSession.chat)
            .join(TelegramSession, TelegramSession.owner == Account.id)
            .where(TelegramSession.chat.in_(allowed))
        )
    )


def survey_progress(app, accounts):
    from nutrium.telegram_identity import TelegramDiary

    owners = [account.id for account, _ in accounts]
    records = {
        (r.owner, r.kind, r.key): r
        for r in app.db.scalars(
            select(Record).where(
                Record.owner.in_(owners),
                Record.kind.in_(("mini_test", "mini_survey")),
            )
        )
    }
    result = {}
    for account, _ in accounts:
        enrolled = records.get((account.id, "mini_test", "enrolled"))
        completed = records.get((account.id, "mini_survey", "completed"))
        draft = records.get((account.id, "mini_survey", "draft_v2"))
        if not enrolled:
            status = "not_enrolled"
        elif enrolled.created + timedelta(hours=168) > app.now:
            status = "not_due"
        elif completed:
            status = (
                "completed" if completed.data.get("_version") == VERSION else "completed_legacy"
            )
        elif (
            not account.profile
            or TelegramDiary(app.db, app.settings, account, app.now).profile_review_required
        ):
            status = "unavailable"
        else:
            status = "started" if draft else "awaiting"
        result[account.id] = (status, enrolled, completed)
    return result


def testers(app, data):
    db = app.db
    accounts = registered_testers(app)
    progress = survey_progress(app, accounts)
    now = app.now.astimezone(UTC)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = today - timedelta(days=6)
    opened = {
        r.owner: r.created
        for r in db.scalars(
            select(Record).where(
                Record.kind == "pilot_open", Record.key == "last", Record.created <= now
            )
        )
    }
    days = defaultdict(set)
    for row in db.scalars(
        select(Record).where(
            Record.kind == "pilot_open_day", Record.created >= cutoff, Record.created <= now
        )
    ):
        days[row.owner].add(row.key)
    food_counts = dict(
        db.execute(
            select(Entry.owner, func.count()).where(Entry.kind == "food").group_by(Entry.owner)
        ).all()
    )
    logging = defaultdict(set)
    for owner, confirmed in db.execute(
        select(Entry.owner, Entry.confirmed).where(
            Entry.kind == "food", Entry.confirmed >= cutoff, Entry.confirmed <= now
        )
    ):
        logging[owner].add(confirmed.astimezone(UTC).date())
    costs = defaultdict(list)
    for row in period_rows(app, data):
        costs[row.owner].append(row)
    result = []
    for account, chat in accounts:
        status, enrolled, _ = progress[account.id]
        last_open = opened.get(account.id)
        result.append(
            {
                "id": str(account.id),
                "chat": str(chat),
                "created": account.created.isoformat(),
                "enrolled": enrolled.created.isoformat() if enrolled else None,
                "last_open": last_open.isoformat() if last_open else None,
                "opened_today": last_open is not None and last_open >= today,
                "active_days": len(days[account.id]),
                "design": account.settings.get("appearance"),
                "food_count": food_counts.get(account.id, 0),
                "logging_days": len(logging[account.id]),
                "survey": status,
                "costs": provider_breakdown(costs[account.id]),
            }
        )
    return result


def members(app):
    registered = set(app.db.scalars(select(TelegramSession.chat)))
    admins = app.settings.administrator_ids
    return [
        {"chat": str(chat), "admin": chat in admins, "registered": chat in registered}
        for chat in sorted(admitted_ids(app.db, app.settings))
    ]


def surveys(app):
    accounts = registered_testers(app)
    progress = survey_progress(app, accounts)
    rows = sorted(
        (completed for _, _, completed in progress.values() if completed is not None),
        key=lambda r: r.created,
        reverse=True,
    )
    return {
        "version": VERSION,
        "sections": SECTIONS,
        "questions": QUESTIONS,
        "participants": [
            {"id": str(account.id), "chat": str(chat), "survey": progress[account.id][0]}
            for account, chat in accounts
        ],
        "responses": [
            {"owner": str(r.owner), "created": r.created.isoformat(), "answers": r.data}
            for r in rows
        ],
    }


FEEDBACK_LIMIT = 1000


def feedback(app, *, detail=None, with_status=False):
    conditions = (Record.kind == "feedback", Record.created > app.now - timedelta(days=30))
    if detail is not None:
        row = app.db.scalar(select(Record).where(*conditions, Record.id == detail))
        if row is None:
            return []
        return [
            {
                "id": row.id,
                "owner": str(row.owner),
                "created": row.created.isoformat(),
                "data": row.data,
                "attachments": len(row.data.get("miniapp_images") or [])
                + bool(row.data.get("screenshot"))
                + len(row.data.get("photos") or []),
            }
        ]

    # Project list metadata in the database; never transfer image bodies or
    # diagnostic context to Python when listing feedback.
    fields = ("text", "design", "screen", "audience")
    if app.db.bind.dialect.name == "postgresql":

        def array_count(key):
            value = Record.data[key]
            return case(
                (func.jsonb_typeof(value) == "array", func.jsonb_array_length(value)), else_=0
            )
    else:

        def array_count(key):
            path = f"$.{key}"
            return case(
                (
                    func.json_type(Record.data, path) == "array",
                    func.json_array_length(Record.data, path),
                ),
                else_=0,
            )

    attachments = (
        array_count("miniapp_images")
        + array_count("photos")
        + case((Record.data["screenshot"].as_string() != "", 1), else_=0)
    )
    rows = app.db.execute(
        select(
            Record.id,
            Record.owner,
            Record.created,
            *(Record.data[key].as_string().label(key) for key in fields),
            attachments.label("attachments"),
        )
        .where(*conditions)
        .order_by(Record.created.desc(), Record.id.desc())
        .limit(FEEDBACK_LIMIT + 1)
    ).all()
    items = [
        {
            "id": r.id,
            "owner": str(r.owner),
            "created": r.created.isoformat(),
            "data": {key: getattr(r, key) for key in fields},
            "attachments": r.attachments,
        }
        for r in rows[:FEEDBACK_LIMIT]
    ]
    # Older clients still expect the array while a release is being adopted.
    return {"items": items, "truncated": len(rows) > FEEDBACK_LIMIT} if with_status else items


def lock_balances(app):
    if app.db.bind.dialect.name == "postgresql":
        app.db.execute(select(func.pg_advisory_xact_lock(3, 1)))


def balance_record(app, kind, key, data=None):
    row = app.db.get(ProviderBalanceRecord, (kind, key))
    if row is None and data is not None:
        row = ProviderBalanceRecord(kind=kind, key=key, created=app.now, data=data)
        app.db.add(row)
    return row


def manual_balances(app):
    rows = app.db.scalars(
        select(ProviderBalanceRecord).where(ProviderBalanceRecord.kind == "admin_balance")
    ).all()
    return {
        row.key: {"amount": row.data["amount"], "at": row.created.isoformat(), "source": "manual"}
        for row in rows
    }


def nodul_counter(app):
    """The key's spending counter is not the payer's wallet balance."""
    import httpx

    key = app.settings.nodul_key.get_secret_value()
    if not key or app.settings.synthetic:
        return None
    try:
        response = httpx.get(
            "https://router.nodul.ru/api/v1/key",
            headers={"Authorization": "Bearer " + key},
            timeout=5,
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()["data"]
        usage = number(data["usage"])
        reset = data["limit_reset"]
        if (
            usage is None
            or data.get("currency") != "PnP"
            or reset not in (None, "daily", "weekly", "monthly")
        ):
            return None
        local = app.now.astimezone(ZoneInfo("Europe/Moscow")).date()
        period = (
            local.isoformat()
            if reset == "daily"
            else (local - timedelta(days=local.weekday())).isoformat()
            if reset == "weekly"
            else local.isoformat()[:7]
            if reset == "monthly"
            else "lifetime"
        )
        return {
            "usage": usage,
            "reset": reset,
            "period": period,
            "key": hashlib.sha256(key.encode()).hexdigest(),
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return None


def nodul_ledger(app):
    return balance_record(app, "admin_nodul_balance", "wallet")


def nodul_balance(app):
    row = nodul_ledger(app)
    if row is None:
        return {"source": "unavailable"}
    d = row.data
    confirmed = d["confirmed_pnp"]
    topups = d.get("topups_pnp", 0)
    result = {
        "confirmed_pnp": confirmed,
        "confirmed_at": row.created.isoformat(),
        "topups_pnp": topups,
        "source": "estimated",
        "at": app.now.isoformat(),
    }
    anchor, current = d.get("counter"), nodul_counter(app)
    same = bool(
        anchor and current and all(anchor[k] == current[k] for k in ("key", "reset", "period"))
    )
    # A reset or rotation breaks the counter baseline even if it later grows again.
    invalid = d.get("counter_invalid", False) or bool(
        anchor and current and (not same or current["usage"] < d.get("last_usage", anchor["usage"]))
    )
    if invalid and not d.get("counter_invalid"):
        row.data = {**d, "counter_invalid": True}
    if same and not invalid:
        spent = current["usage"] - anchor["usage"]
        row.data = {**d, "last_usage": current["usage"]}
        result.update(source="calculated", method="key", spent_pnp=spent)
    elif row.created >= app.now - timedelta(days=90):
        # Never combine local costs with the cumulative API delta. Local history
        # is a separate, potentially incomplete estimate and excludes other keys.
        rows = app.db.scalars(select(ModelCost).where(ModelCost.created >= row.created)).all()
        costs = summarize([r for r in rows if provider(r) == "nodul"])
        known_delta = (
            max(0, d.get("last_usage", anchor["usage"]) - anchor["usage"]) if anchor else 0
        )
        spent = max(known_delta, (costs["reported"] + costs["estimated"]) / 100)
        result.update(method="local", spent_pnp=spent, unknown=costs["unknown"], reconcile=True)
    else:
        return {**result, "source": "unavailable", "reconcile": True}
    pnp = confirmed + topups - spent
    return {**result, "amount_pnp": pnp, "amount": pnp * 100}


def change_nodul_balance(app, action, data):
    amount = number(data.get("amount_pnp"))
    try:
        operation = UUID(data.get("operation")).hex
    except (TypeError, ValueError, AttributeError) as error:
        raise RuleError("Некорректный идентификатор операции.") from error
    if amount is None or amount > 1_000_000 or (action == "admin_nodul_topup" and amount == 0):
        raise RuleError("Проверьте количество PnP.")
    lock_balances(app)
    receipt = balance_record(app, "admin_nodul_op", operation)
    if receipt:
        if receipt.data != {"action": action, "amount": amount}:
            raise RuleError("Идентификатор уже использован.")
        return {"ok": True}
    row = nodul_ledger(app)
    if action == "admin_nodul_set":
        if row is None:
            row = balance_record(app, "admin_nodul_balance", "wallet", {})
        row.created = app.now
        row.data = {"confirmed_pnp": amount, "topups_pnp": 0, "counter": nodul_counter(app)}
    else:
        if row is None:
            raise RuleError("Сначала укажите текущий баланс.")
        row.data = {**row.data, "topups_pnp": row.data.get("topups_pnp", 0) + amount}
    balance_record(app, "admin_nodul_op", operation, {"action": action, "amount": amount})
    return {"ok": True}


def balances(app):
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    lock_balances(app)
    manual = manual_balances(app)
    manual["nodul"] = nodul_balance(app)
    if app.settings.synthetic:
        return manual
    routes = {
        "polza": ("https://polza.ai/api/v2/balance", app.settings.polza_key.get_secret_value()),
        "routerai": (
            "https://routerai.ru/api/v1/credits",
            app.settings.routerai_key.get_secret_value(),
        ),
    }

    # No redirects or user-provided destinations; credentials are never returned.
    def fetch(item):
        name, (url, key) = item
        if not key:
            return name, manual.get(name, {"source": "unavailable"})
        cache_key = (name, hashlib.sha256(key.encode()).hexdigest())
        with _balance_lock:
            saved = _balance_cache.get(cache_key)
            if saved and app.now - saved[0] < timedelta(minutes=1):
                return name, saved[1]
        try:
            response = httpx.get(
                url, headers={"Authorization": "Bearer " + key}, timeout=5, follow_redirects=False
            )
            response.raise_for_status()
            payload = response.json()
            value = (
                payload["amount"]
                if name == "polza"
                else payload["data"].get("credits", payload["data"].get("total_credits"))
            )
            value = float(value)
            if not math.isfinite(value):
                raise ValueError("Invalid balance")
            result = {"source": "live", "amount": value, "at": app.now.isoformat()}
            if name == "polza" and "available" in payload:
                value = float(payload["available"])
                if math.isfinite(value):
                    result["available"] = value
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            result = (
                {**saved[1], "source": "stale"}
                if saved and saved[1].get("amount") is not None
                else {
                    **manual.get(name, {}),
                    "source": "manual" if name in manual else "unavailable",
                    "error": True,
                }
            )
        with _balance_lock:
            _balance_cache[cache_key] = (app.now, result)
        return name, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        return {**manual, **dict(pool.map(fetch, routes.items()))}


def dispatch(app, action, data):
    if action == "admin_status":
        # Older loaded clients also understand this status shape; their password
        # grants no longer confer any authority.
        authorized = available(app)
        return {"available": authorized, "unlocked": authorized}
    require(app)
    if action == "admin_members":
        return members(app)
    if action == "admin_add_tester":
        try:
            chat = telegram_id(data.get("chat", ""))
        except (ValueError, AttributeError) as error:
            raise RuleError("Укажите корректный Telegram ID.") from error
        return {"chat": str(chat), "added": add_tester(app.db, app.settings, chat)}
    if action == "admin_system_status":
        from nutrium.system_status import status

        return status(app)
    if action == "admin_expenses":
        return expenses(app)
    if action == "admin_testers":
        return testers(app, data)
    if action == "admin_provider_stats":
        return provider_breakdown(period_rows(app, data))
    if action == "admin_surveys":
        return surveys(app)
    if action == "admin_feedback":
        return feedback(app, with_status=data.get("with_status") is True)
    if action == "admin_feedback_detail":
        rows = feedback(app, detail=data.get("id", ""))
        if not rows:
            raise RuleError("Отзыв недоступен.")
        return rows[0]
    if action == "admin_feedback_delete":
        row = app.db.get(Record, data.get("id"))
        if row and row.kind == "feedback":
            app.db.delete(row)
        return {"ok": True}
    if action == "admin_balances":
        return balances(app)
    if action in ("admin_nodul_set", "admin_nodul_topup"):
        return change_nodul_balance(app, action, data)
    if action == "admin_balance_set":
        key = data.get("provider")
        amount = number(data.get("amount"))
        if key not in ("polza", "routerai") or amount is None:
            raise RuleError("Проверьте баланс.")
        lock_balances(app)
        row = balance_record(app, "admin_balance", key, {})
        row.data = {"amount": amount}
        row.created = app.now
        return {"ok": True}
    raise RuleError("Действие недоступно.")
