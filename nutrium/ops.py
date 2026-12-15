"""Health, metrics, and deletion replay before database restoration."""

import argparse
import fcntl
import json
import os
import re
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import median

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, select

from nutrium.application import Diary, account_key, uid
from nutrium.config import Settings
from nutrium.providers import nonnegative_number
from nutrium.storage import (
    Account,
    Deletion,
    Draft,
    Job,
    ModelCost,
    Record,
    TelegramSession,
    sessions,
)


@contextmanager
def journal_lock(path):
    fd = os.open(f"{path}.lock", os.O_CREAT | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_deletion(path, key, cutoff, operation="account", *, require_existing=False):
    if not path:
        if require_existing:
            raise FileNotFoundError("The persistent deletion journal is missing.")
        return
    payload = json.dumps({"account_key": key, "cutoff": cutoff.isoformat(), "operation": operation})
    with journal_lock(path):
        flags = os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW
        fd = os.open(path, flags if require_existing else flags | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as stream:
            stream.write(payload + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        # The record must survive crashes even when the journal was just created.
        directory = os.open(Path(path).parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def read_journal(journal, *, required=False):
    file = Path(journal)
    if not file.exists():
        if required:
            raise RuntimeError(
                "The current persistent deletion journal is required for restoration."
            )
        return []
    records = []
    with file.open() as stream:
        for line in stream:
            try:
                row = json.loads(line)
                key = row["account_key"]
                cutoff = datetime.fromisoformat(row["cutoff"])
                operation = row.get("operation", "account")
                if (
                    not isinstance(key, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", key)
                    or cutoff.utcoffset() is None
                    or operation not in ("account", "diary")
                ):
                    raise ValueError
            except (ValueError, TypeError, KeyError, AttributeError):
                raise RuntimeError("Invalid deletion journal record.") from None
            records.append((key, cutoff, operation))
    return records


def replay(factory, settings, journal, now):
    secret = settings.deletion_secret.get_secret_value()
    if not settings.synthetic:
        if len(secret) < 32:
            raise RuntimeError("The original deletion secret is required for restoration.")
        if not journal or not Path(journal).is_file() or Path(journal).is_symlink():
            raise RuntimeError(
                "The current persistent deletion journal is required for restoration."
            )
    external = []
    if journal:
        with journal_lock(journal):
            external = read_journal(journal, required=not settings.synthetic)
    with factory.begin() as db:
        recorded = {
            (row.account_key, row.cutoff, row.operation) for row in db.scalars(select(Deletion))
        }
        recent = sorted(set(external) | recorded, key=lambda item: item[1], reverse=True)
        owners = {
            account_key(account.id, secret or "synthetic-ledger"): account
            for account in db.scalars(select(Account))
        }
        removed = 0
        cleared = set()
        for key, cutoff, operation in recent:
            account = owners.get(key)
            if account and account.created <= cutoff:
                if operation == "account":
                    db.delete(account)
                    del owners[key]
                    removed += 1
                elif operation == "diary" and key not in cleared:
                    if account.profile and (key, cutoff, operation) not in recorded:
                        Diary(db, settings, account, cutoff).clear(restoration=True)
                    cleared.add(key)
            db.merge(Deletion(account_key=key, cutoff=cutoff, operation=operation))
    return removed


def quarantine_pending(factory, instant):
    """A restored database cannot know whether a pre-restore send reached Telegram."""
    with factory.begin() as db:
        for job in db.scalars(select(Job).where(Job.status.in_(("ready", "running", "sending")))):
            record_id = job.data.get("id")
            report = (
                db.get(Record, record_id)
                if job.kind == "report" and isinstance(record_id, str) and record_id
                else None
            )
            if report and report.kind == "report" and report.owner == job.owner:
                report.data = {**report.data, "delivery": "uncertain", "delivered": False}
            job.status, job.data = "uncertain", {}
        for account in db.scalars(select(Account)):
            account.generation = uid()
            account.settings = {**account.settings, "_recovered_at": instant.isoformat()}
        for state in db.scalars(select(TelegramSession)):
            state.revision += 1
            state.message_id = None
            state.screen = {}
        for draft in db.scalars(select(Draft).where(Draft.state == "open")):
            if draft.data.get("processing"):
                draft.state = "canceled"
                if draft.data.get("mini"):
                    draft.data = {}
                    continue
            draft.data = {
                key: value
                for key, value in draft.data.items()
                if key
                not in ("source_ids", "source_batch", "reservation", "media", "audio", "input_text")
            }
        for quota in db.scalars(select(Record).where(Record.kind == "quota")):
            if quota.data.get("state") == "reserved":
                quota.data = {**quota.data, "state": "released"}


def provider_summary(rows):
    """Aggregated recognition metadata only, split by route and attempt role."""
    groups = {}
    for data in rows:
        if data.get("category") != "mini_food":
            continue
        provider = data.get("provider", "polza")
        role = data.get("attempt_role", "legacy")
        group = groups.setdefault(provider, {}).setdefault(
            role,
            {
                "calls": 0,
                "results": Counter(),
                "http_statuses": Counter(),
                "failure_reasons": Counter(),
                "reported_cost_rub": 0.0,
                "unknown_cost_calls": 0,
                "estimated_only_cost_rub": 0.0,
                "estimated_only_calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "latencies": [],
            },
        )
        group["calls"] += 1
        group["results"][data.get("result", "unknown")] += 1
        if data.get("http_status") is not None:
            group["http_statuses"][str(data["http_status"])] += 1
        if data.get("failure_reason"):
            group["failure_reasons"][data["failure_reason"]] += 1
        if nonnegative_number(data.get("cost_rub")):
            group["reported_cost_rub"] += data["cost_rub"]
        else:
            group["unknown_cost_calls"] += 1
            if nonnegative_number(data.get("estimated_cost_rub")):
                group["estimated_only_calls"] += 1
                group["estimated_only_cost_rub"] += data["estimated_cost_rub"]
        for key in ("prompt_tokens", "completion_tokens"):
            if nonnegative_number(data.get(key)):
                group[key] += data[key]
        if nonnegative_number(data.get("ms")):
            group["latencies"].append(data["ms"])
    for provider in groups.values():
        for group in provider.values():
            times = sorted(group.pop("latencies"))
            group["p50_ms"] = median(times) if times else None
            group["p95_ms"] = times[ceil(0.95 * len(times)) - 1] if times else None
    return groups


def oldest_ready_seconds(db, now):
    oldest = db.scalar(select(func.min(Job.due)).where(Job.status == "ready"))
    return max(0, int((now - oldest).total_seconds())) if oldest else 0


def oldest_expired_lease_seconds(db, now):
    oldest = db.scalar(select(func.min(Job.due)).where(Job.status.in_(("running", "sending"))))
    return max(0, int((now - oldest).total_seconds())) if oldest else 0


def metrics(factory, now):
    cutoff = now - timedelta(days=7)
    with factory() as db:
        costs = db.scalars(select(ModelCost).where(ModelCost.created >= cutoff)).all()
        by_category = Counter()
        calls = Counter()
        unknown = Counter()
        for row in costs:
            category = row.data["category"]
            if (cost := row.data.get("cost_rub")) is None:
                unknown[category] += 1
            else:
                by_category[category] += cost
            calls[f"{category}/{row.data['result']}"] += 1
        statuses = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
        lag = oldest_ready_seconds(db, now)
        expired = db.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.status.in_(("sending", "running")),
                Job.due <= now,
            )
        )
        oldest_inflight = db.scalar(
            select(func.min(Job.created)).where(Job.status.in_(("sending", "running")))
        )
        return {
            "oldest_ready_seconds": lag,
            "jobs": statuses,
            "expired_leases": expired,
            "oldest_inflight_seconds": max(0, int((now - oldest_inflight).total_seconds()))
            if oldest_inflight
            else 0,
            "model_unknown_cost_7d": dict(unknown),
            "model_cost_rub_7d": dict(by_category),
            "model_calls_7d": dict(calls),
            "recognition_providers_7d": provider_summary(row.data for row in costs),
        }


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    health = commands.add_parser("health")
    health.add_argument("--worker", action="store_true")
    commands.add_parser("metrics")
    restore = commands.add_parser("replay-deletions")
    restore.add_argument("--journal")
    args = parser.parse_args()
    settings = Settings()
    factory = sessions(settings.database_url)
    now = datetime.now(UTC)
    if args.command == "health":
        settings.check_journal()
        with factory.kw["bind"].connect() as connection:
            current = MigrationContext.configure(connection).get_current_heads()
            expected = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
            if set(current) != set(expected):
                raise SystemExit("Migrations are pending.")
        if args.worker:
            with factory() as db:
                if oldest_ready_seconds(db, now) > 180:
                    raise SystemExit("Job lag exceeds three minutes.")
                if oldest_expired_lease_seconds(db, now) > 180:
                    raise SystemExit("Job lease has been expired for over three minutes.")
    elif args.command == "metrics":
        print(json.dumps(metrics(factory, now), sort_keys=True))
    else:
        restored = replay(factory, settings, args.journal or settings.deletion_journal, now)
        quarantine_pending(factory, now)
        print(f"Deleted accounts removed from restoration: {restored}. Pending jobs quarantined.")


if __name__ == "__main__":
    main()
