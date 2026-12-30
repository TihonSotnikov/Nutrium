"""Consume Mini App model and Telegram notification jobs."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from sqlalchemy import case, select
from sqlalchemy.orm import aliased

from nutrium.config import Settings
from nutrium.scheduling import sweep
from nutrium.storage import Job, Record, sessions
from nutrium.telegram_identity import TelegramDiary as Diary

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=3)
# The screen kind is accepted only for queued weight notices from older releases.
DELIVERY_KINDS = ("mini_survey_notice", "proposal", "report", "reminder", "screen")
MODEL_KINDS = ("mini_food", "mini_voice")


def now():
    return datetime.now(UTC)


def complete(job, status="done"):
    job.status, job.data = status, {}


def supported(job):
    if job.kind == "screen":
        background = job.data.get("background")
        return isinstance(background, dict) and isinstance(background.get("reminder"), dict)
    return job.kind in (*DELIVERY_KINDS, *MODEL_KINDS)


def eligible(app, job):
    if (
        not app
        or job.owner != app.owner
        or job.generation != app.account.generation
        or not app.identity
        or not supported(job)
        or app.profile_review_required
    ):
        return False
    if job.kind == "mini_survey_notice":
        from nutrium.weekly_survey import notice_current

        return notice_current(app, job)
    if not app.weight_recording and job.kind in (
        "report",
        "proposal",
        "reminder",
        "screen",
    ):
        return False
    if job.kind == "mini_voice" and app.now - job.created >= timedelta(hours=24):
        return False
    if job.kind == "proposal":
        return app.access() in ("trial", "paid") and app.mode != "tracker"
    return app.access() in ("trial", "paid") and (
        not job.data.get("personal") or app.mode != "tracker"
    )


def candidate(factory, *, delivery=None):
    active = aliased(Job)
    with factory() as db:
        instant = now()
        query = select(Job.id, Job.owner).where(
            Job.status.in_(("ready", "running", "sending")), Job.due <= instant
        )
        if delivery is True:
            query = query.where(Job.kind.in_(DELIVERY_KINDS))
        elif delivery is False:
            query = query.where(Job.kind.not_in(DELIVERY_KINDS))
        return db.execute(
            query.where(
                ~select(active.id)
                .where(
                    active.owner == Job.owner,
                    active.id != Job.id,
                    active.due > instant,
                    active.status == "sending",
                    active.kind.in_(DELIVERY_KINDS),
                )
                .exists()
                | Job.kind.not_in(DELIVERY_KINDS)
            )
            .order_by(
                case((Job.kind.in_(DELIVERY_KINDS), 0), else_=1),
                Job.due,
                Job.id,
            )
            .limit(1)
        ).first()


def delivery_record(app, job, status):
    if (
        job.kind == "report"
        and (report_id := job.data.get("id"))
        and (row := app.db.get(Record, report_id))
        and row.owner == app.owner
    ):
        row.data = {**row.data, "delivery": status, "delivered": status == "delivered"}


def claim(factory, settings, key, owner) -> tuple[str, int] | None:
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if (
            not app
            or not job
            or job.owner != owner
            or job.status not in ("ready", "running", "sending")
            or job.due > app.now
        ):
            return None
        if job.status == "sending":
            # A send may already have reached Telegram; never blindly repeat it.
            delivery_record(app, job, "uncertain")
            complete(job, "uncertain")
            return None
        if not eligible(app, job):
            if app.profile_review_required and job.kind in MODEL_KINDS:
                app.deactivate_personal()
                return None
            app.finish_reservation(job.data.get("reservation"), "released")
            complete(job, "canceled")
            return None
        if job.kind in DELIVERY_KINDS and app.db.scalar(
            select(Job.id)
            .where(
                Job.owner == owner,
                Job.id != job.id,
                Job.due > app.now,
                Job.status == "sending",
                Job.kind.in_(DELIVERY_KINDS),
            )
            .limit(1)
        ):
            return None
        job.status = "sending" if job.kind in DELIVERY_KINDS else "running"
        job.attempts += 1
        job.due = app.now + LEASE
        return job.kind, job.attempts


def crash_job(factory, settings, owner, key, attempt):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        # A long provider call can fail after another consumer reclaimed the job.
        if (
            not app
            or not job
            or job.owner != owner
            or job.generation != app.account.generation
            or job.attempts != attempt
            or job.status not in ("running", "sending")
        ):
            return
        if job.status == "sending":
            delivery_record(app, job, "uncertain")
            complete(job, "uncertain")
        elif job.attempts < 3:
            job.status = "ready"
            job.due = app.now + timedelta(seconds=2**job.attempts)
        else:
            if job.kind == "mini_food":
                from nutrium.mini_recognition import current, fail

                fail(
                    app,
                    job,
                    current(app, job, attempt),
                    "Не удалось завершить распознавание. Попробуйте снова.",
                )
            elif job.kind == "mini_voice":
                job.status, job.data = (
                    "failed",
                    {"error": "Не удалось распознать голос. Попробуйте текстом."},
                )
            else:
                complete(job, "failed")


async def run_job(factory, settings, bot, key, owner):
    attempt = None
    try:
        claimed = await asyncio.to_thread(claim, factory, settings, key, owner)
        if not claimed:
            return
        kind, attempt = claimed
        if kind in DELIVERY_KINDS:
            from nutrium.telegram import notify

            await notify(factory, settings, bot, owner, key, now=now)
        elif kind == "mini_voice":
            from nutrium.mini_recognition import run_voice

            await asyncio.to_thread(run_voice, factory, settings, owner, key, attempt)
        elif kind == "mini_food":
            from nutrium.mini_recognition import run as run_mini_food

            await asyncio.to_thread(run_mini_food, factory, settings, owner, key, attempt)
    except Exception as error:  # noqa: BLE001 - keep independent jobs recoverable
        log.error("Job failed (%s)", type(error).__name__)
        if attempt is not None:
            await asyncio.to_thread(crash_job, factory, settings, owner, key, attempt)


async def consume(factory, settings, bot, *, delivery):
    while True:
        if pair := await asyncio.to_thread(candidate, factory, delivery=delivery):
            await run_job(factory, settings, bot, *pair)
        else:
            await asyncio.sleep(0.25)


async def schedule(factory, settings):
    while True:
        try:
            await asyncio.to_thread(sweep, factory, settings, now(), open_diary=Diary.open)
        except Exception as error:  # noqa: BLE001 - keep independent jobs recoverable
            log.error("Scheduler failed (%s)", type(error).__name__)
        await asyncio.sleep(30)


async def run(settings):
    settings.check_deployment()
    factory = sessions(settings.database_url)
    async with Bot(settings.bot_token.get_secret_value()) as bot, asyncio.TaskGroup() as group:
        group.create_task(schedule(factory, settings))
        for delivery in (True, True, False, False):
            group.create_task(consume(factory, settings, bot, delivery=delivery))


def main():
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(Settings()))


if __name__ == "__main__":
    main()
