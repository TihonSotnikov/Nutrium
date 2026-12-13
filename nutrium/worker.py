"""PostgreSQL queue consumer. Network requests run outside model transactions."""

import asyncio
import base64
import binascii
import json
import logging
from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import BufferedInputFile
from pydantic import ValidationError
from sqlalchemy import case, select
from sqlalchemy.orm import aliased

from nutrium.application import uid
from nutrium.config import Settings
from nutrium.controller import abandon_screen_operation, home, show_state
from nutrium.domain import Food, RuleError
from nutrium.inputs import (
    ROUTINE_FIELDS,
    TRAINING_FIELDS,
    classify_routine,
    normalize_activity,
    parse_zone,
    validate_questionnaire,
)
from nutrium.integrations import (
    FALLBACK,
    IMAGE_MAX_BYTES,
    VOICE_MAX_BYTES,
    Outcome,
    image_data,
    polza,
    product_lookup,
    redact,
    transcribe,
)
from nutrium.onboarding import onboarding_step
from nutrium.presentation import TelegramDiary as Diary
from nutrium.presentation import screen_menu
from nutrium.recognition import FoodCandidate, FoodRecognition, safe_copy, update_food_drafts
from nutrium.scheduling import sweep
from nutrium.screens import Screen, render, waiting_screen
from nutrium.storage import Day, Draft, Job, Record, sessions
from nutrium.telegram import (
    RecoveryDelivery,
    deactivate_keyboard,
    deliver,
    edit_waiting_message,
    recovery_menu,
    remove_old,
    telegram_failure,
)

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=3)


def now():
    return datetime.now(UTC)


def complete(job, status="done"):
    job.status, job.data = status, {}


def eligible(app, job):
    if not app or job.generation != app.account.generation:
        return False
    if not app.presentation:
        return False
    if job.kind == "mini_survey_notice":
        from nutrium.weekly_survey import notice_current

        return notice_current(app, job)
    if not app.weight_recording and (
        job.kind in ("report", "proposal", "reminder")
        or job.data.get("background", {}).get("reminder")
    ):
        return False
    if job.kind in (
        "recognize",
        "profile",
        "voice",
        "mini_voice",
    ) and app.now - job.created >= timedelta(hours=24):
        return False
    if job.kind == "screen_cleanup":
        return True
    if job.kind == "data_export":
        return bool(app.profile)
    if job.kind == "feedback_export":
        from nutrium.beta import admin_allowed

        return admin_allowed(app)
    if job.kind == "screen" and job.data.get("background", {}).get("name") == "feedback_ack":
        from nutrium.beta import feedback_allowed

        return feedback_allowed(app)
    if job.kind == "screen" and job.data.get("background", {}).get("name") == "model_reply":
        return app.access() in ("trial", "paid") and (
            not app.neutral_diary or job.data["background"].get("neutral") is True
        )
    if job.kind == "completeness" or job.kind == "proposal":
        return app.access() in ("trial", "paid") and app.mode != "tracker"
    if job.kind == "voice":
        return (
            app.access() in ("onboarding", "paid", "trial")
            and app.presentation.screen.get("name") == "voice_status"
            and app.presentation.revision == job.data["revision"]
        )
    if job.kind == "profile":
        return (
            app.account.questionnaire is not None
            and app.access() in ("onboarding", "paid", "trial")
            and app.account.questionnaire.get("_pending_key") == job.key
        )
    if job.kind == "screen" and job.data.get("background", {}).get("name") in ("receipt", "guide"):
        return app.access() != "blocked"
    if job.kind == "screen" and not job.data.get("background"):
        if job.data["revision"] != app.presentation.revision:
            return False
        if not job.data["protected"]:
            return app.access() != "blocked" or app.presentation.screen["name"] in (
                "access",
                "delete",
            )
    return app.access() in ("trial", "paid") and (
        not job.data.get("personal") or app.mode != "tracker"
    )


DELIVERY_KINDS = (
    "mini_survey_notice",
    "screen",
    "screen_cleanup",
    "completeness",
    "proposal",
    "report",
    "feedback_export",
    "data_export",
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
                    (active.status == "sending")
                    | ((active.kind == "screen_cleanup") & (active.status == "running")),
                    active.kind.in_(DELIVERY_KINDS),
                )
                .exists()
                | Job.kind.not_in(DELIVERY_KINDS)
            )
            .order_by(
                case(
                    (
                        Job.key.like("receipt:%")
                        | Job.key.like("feedback:%")
                        | (Job.key == "guide")
                        | Job.kind.in_(("data_export", "feedback_export")),
                        -1,
                    ),
                    (
                        (Job.kind == "screen_cleanup")
                        & (Job.data["controls"].as_boolean().is_not(False)),
                        -2,
                    ),
                    (Job.kind == "screen_cleanup", 2),
                    (Job.kind.in_(DELIVERY_KINDS), 0),
                    else_=3,
                ),
                Job.due,
                Job.id,
            )
            .limit(1)
        ).first()


def claim(factory, settings, key, owner):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if (
            not app
            or not job
            or job.status not in ("ready", "running", "sending")
            or job.due > app.now
        ):
            return None
        if job.status == "sending":
            repair_uncertain_passive(app, job)
            delivery_record(app, job, "uncertain")
            delivery_diagnostic(
                app,
                job,
                job.data.get("background", {}).get("name", job.kind),
                "uncertain",
                {"reason": "lease_expired"},
            )
            complete(job, "uncertain")
            return None
        if not eligible(app, job):
            if job.kind == "voice":
                app.release_food_reservation(job.data.get("reservation"))
            else:
                app.finish_reservation(job.data.get("reservation"), "released")
            if job.kind == "profile":
                clear_profile_pending(app, job)
            complete(job, "canceled")
            return None
        if job.kind in DELIVERY_KINDS and app.db.scalar(
            select(Job.id)
            .where(
                Job.owner == owner,
                Job.id != job.id,
                Job.due > app.now,
                (Job.status == "sending")
                | ((Job.kind == "screen_cleanup") & (Job.status == "running")),
            )
            .limit(1)
        ):
            return None
        job.status = (
            "sending" if job.kind in DELIVERY_KINDS and job.kind != "screen_cleanup" else "running"
        )
        job.attempts += 1
        job.due = app.now + LEASE
        return job.kind


def defer(job, instant, delay, status="ready"):
    job.due = instant + timedelta(seconds=delay)
    job.status = status


def passive_job(job):
    return bool(job.data.get("background")) or job.kind in (
        "proposal",
        "completeness",
        "report",
        "data_export",
        "feedback_export",
    )


def repair_uncertain_passive(app, job):
    if app and app.presentation and passive_job(job):
        state = job.data.get("background", {})
        if state.get("name") in ("meal_offer", "survey", "model_reply"):
            return
        if state.get("reminder"):
            return
        notice = {
            "feedback_ack": "Отзыв сохранён.",
            "receipt": "Запись сохранена.",
        }.get(job.data.get("background", {}).get("name"))
        if notice:
            app.defer_inputs(job.data.get("source_ids", ()))
        app.refresh_screen(notice=notice)


def delivery_diagnostic(app, job, screen, status, failure):
    from nutrium.beta import feedback_allowed

    if failure:
        log.warning(
            "Telegram delivery job=%s screen=%s outcome=%s detail=%s",
            job.id,
            screen,
            status,
            failure,
        )
    if feedback_allowed(app):
        data = {
            "type": "delivery",
            "time": app.now.isoformat(),
            "operation": job.id,
            "screen": screen,
            "result": status,
            "attempt": job.attempts,
            **(failure or {}),
        }
        if screen == "feedback_ack" and job.key.startswith("feedback:"):
            data["feedback"] = job.key.removeprefix("feedback:")
        app.record("diagnostic", uid(), data)


def delivery_record(app, job, status):
    if job.kind == "report" and (row := app.db.get(Record, job.data["id"])):
        row.data = {**row.data, "delivery": status, "delivered": status == "delivered"}


def background_screen(app, job, state):
    from nutrium.screens import food_name, nutrition

    if job.kind == "completeness":
        day = app.owned(Day, job.data["day"])
        if day.status is not None or not day.prompt:
            return None
        state = {"name": "completeness", "day": day.id}
        screen = Screen(
            "Вы записали всё, что съели за этот день?",
            title="Уточнение за " + datetime.fromisoformat(day.label).strftime("%d.%m"),
            buttons=[[("Да", "complete"), ("Нет", "incomplete")]],
        )
    elif job.kind == "proposal":
        draft = app.owned(Draft, job.data["draft"])
        if draft.state != "open" or not app.proposal_valid(draft.data):
            return None
        state = {"name": "proposal", "draft": draft.id}
        target = app.target()
        current = nutrition(app.target_values(target)) if target else "Цели пока нет"
        goal_reached = bool(draft.data.get("goal_profile"))
        explanation = (
            "По нескольким измерениям вы достигли выбранного веса. Можно перейти к поддержанию."
            if goal_reached
            else "Оценка учитывает записи о питании и динамику веса."
        )
        screen = Screen(
            explanation,
            sections=[("Сейчас", current), ("Предложение", nutrition(draft.data["target"]))],
            title="Вы достигли выбранного веса" if goal_reached else "Обновить дневную цель?",
            buttons=[[("Посмотреть цель", "proposal")], [("Оставить текущую", "dismiss")]],
            styles={"proposal": "primary"},
        )
    elif state["name"] == "meal_offer":
        offer = app.record("meal_offer", state["offer"])
        screen = Screen(
            food_name(Food.from_snapshot(offer.data["food"]))
            + "\n\nВы записали это блюдо больше 3 раз за последние 7 дней.",
            [[("Добавить", "add"), ("Не добавлять", "decline")]],
            title="Добавить в сохранённые блюда?",
            styles={"add": "primary"},
        )
    elif state.get("reminder"):
        screen = Screen(
            "Если удобно, запишите сегодняшнее измерение.",
            title="Напоминание о взвешивании",
            buttons=[[("Записать вес", "weight")]],
            styles={"weight": "primary"},
        )
    else:
        screen = render(app, state)
        if state["name"] == "report":
            screen.buttons = [[("Открыть отчёт", "report")]]
            screen.styles = {}
        elif state["name"] in ("guide", "receipt"):
            screen.buttons = [
                [button for button in row if state["name"] == "guide" and button[1] == "how"]
                for row in screen.buttons
            ]
            screen.buttons = [row for row in screen.buttons if row]
            screen.styles = {}
    return state, screen


async def send_screen(factory, settings, bot, owner, key):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not app or not job or job.status != "sending":
            return
        background = passive_job(job)
        state = job.data.get("background") or app.presentation.screen
        if not isinstance(state, dict):
            state = {}
        if job.kind == "report":
            state = {
                "name": "report",
                "id": job.data["id"],
                "scheduled": job.data["scheduled"],
                "clock": job.data["clock"],
            }
        if not eligible(app, job) or (
            background
            and job.kind not in ("proposal", "completeness")
            and not app.notification_current(state, for_delivery=True)
        ):
            delivery_record(app, job, "canceled")
            complete(job, "canceled")
            return
        from nutrium.beta import feedback_allowed

        recovery = (
            recovery_menu(feedback=feedback_allowed(app))
            if (not background and app.profile and app.access() in ("paid", "trial"))
            else None
        )
        recovered = False
        render_failure = None
        try:
            if not isinstance(state.get("name"), str):
                raise TypeError("Invalid screen state")
            if background:
                result = background_screen(app, job, state)
                if result is None:
                    complete(job, "canceled")
                    return
                state, screen = result
            elif state["name"] == "recovery":
                screen = recovery
            else:
                screen = render(app, state)
        except Exception as error:  # noqa: BLE001 - isolate renderer failures from recovery
            log.warning("Screen render failed for %s (%s)", state.get("name"), type(error).__name__)
            if recovery is None:
                delivery_record(app, job, "failed")
                complete(job, "failed")
                return
            screen, recovered = recovery, True
            render_failure = {"reason": "render_error", "exception": type(error).__name__}
        old = app.presentation.message_id
        revision = app.presentation.revision
        menu = "recovery" if recovered else screen_menu(state)
        attempt, chat = job.attempts, app.chat
        stored_screen = app.presentation.screen
        fresh = (
            background
            or bool(job.data.get("fresh"))
            or not isinstance(stored_screen, dict)
            or stored_screen.get("_visible_menu") != menu
        )
        standalone = background and (state.get("reminder") or state["name"] == "meal_offer")
        notice_buttons = screen.buttons if background else []
        if background and not standalone:
            screen.buttons = []
            screen.styles = {}
        elif (
            not background
            and not recovered
            and not screen.temporary
            and state["name"] not in ("food_reply", "meal_saved", "recovery")
        ):
            try:
                controls = app.notification_buttons()
                # Put notification actions above the screen's routine navigation.
                index = len(screen.buttons)
                while index and all(
                    action in ("back", "today", "cancel", "pause")
                    for _, action in screen.buttons[index - 1]
                ):
                    index -= 1
                screen.buttons[index:index] = controls
            except Exception as error:  # noqa: BLE001 - malformed notification must not strand UI
                if recovery is None:
                    complete(job, "failed")
                    return
                screen, recovered, menu, fresh = recovery, True, "recovery", True
                render_failure = {"reason": "notification_error", "exception": type(error).__name__}
        delivery_record(app, job, "sending")

    # Telegram calls must not hold the account advisory lock.
    temporary_id = state.get("_temporary_id")
    fresh = fresh or bool(temporary_id)
    delay = 0
    sent = None
    failure = render_failure
    try:
        async with asyncio.timeout(90):
            sent = await deliver(
                bot,
                chat,
                old,
                f"n:{key}" if standalone else revision,
                screen,
                fresh=fresh,
                notify=background and state["name"] not in ("receipt", "guide", "feedback_ack"),
                standard=recovered or state["name"] in ("feedback_ack", "model_reply", "recovery"),
                recovery=recovery,
            )
        if isinstance(sent, RecoveryDelivery):
            sent, failure, recovered = sent.message_id, sent.failure, True
        status = "recovered" if recovered else "delivered"
    except TelegramRetryAfter as error:
        status, delay = "retry", error.retry_after + 1
        failure = telegram_failure(error)
    except (TelegramNetworkError, TelegramServerError, TimeoutError) as error:
        status, failure = "uncertain", telegram_failure(error)
    except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
        status, failure = "failed", telegram_failure(error)

    cleanup = []
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not app or not job or job.status != "sending" or job.attempts != attempt:
            if sent and sent != old and not background:
                cleanup.append(sent)
        else:
            delivery_diagnostic(app, job, state.get("name", "unknown"), status, failure)
            if status == "retry" and job.attempts < 3:
                if background and not standalone:
                    app.refresh_screen()
                delivery_record(app, job, "queued")
                defer(job, app.now, delay)
            elif background:
                if notice_buttons and (sent or not standalone):
                    if state["name"] == "completeness":
                        day = app.owned(Day, state["day"])
                        label = datetime.fromisoformat(day.label).strftime("%d.%m")
                        notice_buttons = [
                            [
                                (f"Всё записано · {label}", "complete"),
                                (f"Есть пропуски · {label}", "incomplete"),
                            ]
                        ]
                    app.record(
                        "notification",
                        key,
                        {
                            "state": state,
                            "buttons": notice_buttons,
                            "generation": job.generation,
                            "standalone": bool(standalone),
                            "message_id": sent if standalone else None,
                        },
                    )
                if sent:
                    app.consume_sources(job.data.get("source_ids", ()))
                    if state["name"] == "model_reply":
                        app.finish_reservation(state.get("reservation"), "charged")
                    elif standalone:
                        app.retire_obsolete_notifications()
                    else:
                        app.refresh_screen()
                else:
                    if state["name"] == "model_reply" and status != "uncertain":
                        app.release_food_reservation(state.get("reservation"))
                    if not standalone and state["name"] != "model_reply":
                        repair_uncertain_passive(app, job)
                delivery_record(app, job, status)
                complete(job, "done" if sent else "failed" if status == "retry" else status)
            elif sent:
                if app.presentation.revision != revision:
                    if sent != old:
                        app.retire_screen(sent)
                        if old and old != app.presentation.message_id:
                            app.retire_screen(old)
                else:
                    refresh = job.data.get("refresh")
                    app.presentation.message_id = sent
                    stored_screen = app.presentation.screen
                    inputs = (
                        stored_screen.get("_input_ids", ())
                        if isinstance(stored_screen, dict)
                        else ()
                    )
                    if recovered:
                        abandon_screen_operation(app, app.presentation.screen)
                    app.presentation.screen = {
                        **({"name": "recovery"} if recovered else state),
                        "_visible_menu": "recovery" if recovered else menu,
                        "_input_ids": [],
                        "_temporary_id": sent if screen.temporary else None,
                        "_visible_revision": revision,
                    }
                    app.consume_sources(inputs)
                    if old and sent != old:
                        app.retire_screen(old)
                    if refresh:
                        app.presentation.screen = {
                            **app.presentation.screen,
                            "_input_ids": list(inputs),
                        }
                complete(job, "recovered" if recovered else "done")
                if app.presentation.revision == revision and refresh and not recovered:
                    app.refresh_screen()
            else:
                complete(job, "failed" if status == "retry" else status)
    for message in cleanup:
        try:
            await remove_old(bot, chat, message)
        except (TelegramAPIError, TimeoutError):
            log.info("Could not remove a message after account state changed")


async def cleanup_screen(factory, settings, bot, owner, key):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not app or not job or job.status != "running":
            return
        if not eligible(app, job) or app.presentation.message_id == job.data["message_id"]:
            complete(job, "canceled")
            return
        message, chat, attempt = job.data["message_id"], app.chat, job.attempts
        keyboard_only = job.data.get("keyboard_only")
        controls = job.data.get("controls", True)
    delay = None
    failure = None
    try:
        if keyboard_only:
            await bot.edit_message_reply_markup(chat_id=chat, message_id=message)
        else:
            failure = await remove_old(bot, chat, message, controls=controls)
    except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
        if (
            "not modified" not in error.message.casefold()
            and "not found" not in error.message.casefold()
        ):
            failure = telegram_failure(error)
    except TelegramRetryAfter as error:
        delay = error.retry_after + 1
        failure = telegram_failure(error)
    except (TelegramNetworkError, TelegramServerError, TimeoutError) as error:
        delay = 2**attempt
        failure = telegram_failure(error)
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if app and job and job.status == "running" and job.attempts == attempt:
            if failure:
                delivery_diagnostic(app, job, "cleanup", "retry" if delay else "failed", failure)
            if delay and attempt < 3:
                defer(job, app.now, delay)
            else:
                complete(job, "failed" if failure else "done")


def prepare_recognition(factory, settings, owner, key, *, reserve=False, for_lookup=False):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or job.status != "running":
            return None
        if not eligible(app, job):
            app.finish_reservation(job.data.get("reservation"), "released")
            complete(job, "canceled")
            return None
        data = job.data
        draft = db.get(Draft, data["draft"])
        if (
            not draft
            or draft.owner != app.owner
            or (
                draft.state != "open"
                or draft.version != data["version"]
                or draft.updated + timedelta(hours=24) <= app.now
            )
        ):
            if (
                draft
                and draft.owner == app.owner
                and draft.updated + timedelta(hours=24) <= app.now
            ):
                app.cancel(draft)
            app.release_food_reservation(data.get("reservation"))
            complete(job, "canceled")
            return None
        if for_lookup:
            return data, {"known_label": draft.data.get("pending")}, job.attempts
        reservation = app.record("quota", data["reservation"]) if data.get("reservation") else None
        if reserve and (reservation is None or reservation.data["state"] == "released"):
            try:
                app.reserve_food(key)
            except RuleError as error:
                recognition_failed(app, job, notice=str(error))
                complete(job, "canceled")
                return None
            job.data = data = {**data, "reservation": key}
            draft.data = {**draft.data, "reservation": key}
        if reserve:
            from nutrium.beta import prepare_model_call

            if not prepare_model_call(app, job, "food"):
                recognition_failed(
                    app,
                    job,
                    notice="Автоматическое распознавание временно недоступно. "
                    "Попробуйте позже или запишите еду вручную.",
                )
                complete(job, "canceled")
                return None
        payload = {
            "text": redact(data["text"], dates=False),
            "mode": "standard"
            if app.personal_guidance
            else "neutral"
            if app.neutral_diary
            else "general",
            "calendar_today": data.get("calendar_today"),
            "entry_mode": data.get("entry_mode"),
            "voice_available": app.settings.voice_available,
        }
        payload["previous_food_turns"] = data.get("turns", [])[-4:]
        payload["previous_images"] = max(
            0, len(data.get("photo") or []) - data.get("new_photos", 0)
        )
        if draft.kind == "meal" and (name := draft.data.get("name")):
            payload["meal_name"] = redact(name)
        if data.get("label_photo"):
            payload["label_photo"] = True
        payload["clarification"] = data.get("clarification")
        payload["foods"] = draft.data.get("items", [])
        known_label = draft.data.get("pending")
        if known_label:
            payload["known_label"] = {k: v for k, v in known_label.items() if k != "display"}
        return data, payload, job.attempts


class BoundedMedia(BytesIO):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit

    def write(self, data):
        if self.tell() + len(data) > self.limit:
            raise ValueError("Media file too large.")
        return super().write(data)


async def fetch_image(bot, file_id):
    try:
        handle = BoundedMedia(IMAGE_MAX_BYTES)
        await bot.download(file_id, destination=handle, timeout=15)
        return image_data(handle.getvalue())
    except (TelegramAPIError, TimeoutError, OSError, ValueError):
        return None, None


def operation_visible(app, data):
    return app.presentation.screen.get("id") == data["draft"]


def apply_recognition(app, job, value, label):
    data = job.data
    draft = app.owned(Draft, data["draft"])
    state = app.presentation.screen or home(app)
    visible = operation_visible(app, data)
    reservation = data.get("reservation")
    if label:
        value = FoodRecognition(candidates=[FoodCandidate(kind="label", label=label)])
    if not value:
        recognition_failed(app, job)
        return
    intents = {item.kind for item in value.candidates}
    if intents <= {"reply", "unsupported", "ambiguous"}:
        answer = next(
            (answer for item in value.candidates if (answer := safe_copy(item.answer))), None
        )
        if not answer:
            answer = (
                "Уточните, что вы хотите узнать или записать."
                if "ambiguous" in intents
                else "Я могу помочь с дневником питания и пищевой ценностью продуктов."
            )
        if app.neutral_diary:
            answer = (
                "В вашем режиме можно записывать продукты и порции без расчёта калорий и целей."
            )
        if data["initial"]:
            app.edit_draft(draft, reservation=None)
            app.cancel(draft)
        else:
            app.edit_draft(draft, processing=False, request_photos=[])
        if visible:
            destination = state.get("back") or home(app)
            if not data["initial"]:
                destination = {"name": "draft", "id": draft.id, "back": destination}
            show_state(app, destination, fresh=True)
            app.acknowledge(
                f"model_reply:{job.id}",
                {
                    "name": "model_reply",
                    "text": answer,
                    "reservation": reservation,
                    "neutral": app.neutral_diary,
                },
                sources=data.get("source_ids", ()),
            )
        else:
            app.release_food_reservation(reservation)
        return
    if "information" in intents:
        value = value.model_copy(
            update={
                "candidates": [
                    item.model_copy(update={"kind": "food"}) if item.kind == "information" else item
                    for item in value.candidates
                ]
            }
        )
    result = update_food_drafts(
        app,
        value,
        text=data["text"],
        default_day=data["default_day"],
        calendar_today=data["calendar_today"],
        draft=draft,
        reservation=reservation,
        mentioned_day=data.get("mentioned_day"),
        label_photo=data.get("label_photo", False),
    )
    if draft.data.get("processing"):
        app.edit_draft(draft, processing=False, request_photos=[], reservation=None)
        if data.get("initial"):
            app.cancel(draft)
    for candidate in result.drafts:
        changes = {}
        if (
            candidate.kind == "meal"
            and candidate.data.get("meal_id")
            and len(candidate.data.get("items", [])) == 1
        ):
            changes["name"] = candidate.data["items"][0]["name"]
        if reservation:
            changes["reservation"] = reservation
            changes["resolved_reservation"] = reservation
        if data.get("photo"):
            changes["photos"] = data["photo"]
        if changes:
            app.edit_draft(candidate, **changes)
    if draft in result.drafts:
        prior = (
            [*data.get("turns", []), redact(data["text"])[:300]]
            if data["text"]
            else data.get("turns", [])
        )
        app.edit_draft(draft, turns=prior[-4:])
    sources = data.get("source_ids", ())
    only_drafts = not result.issues
    if only_drafts and sources:
        if len(result.drafts) == 1:
            candidate = result.drafts[0]
            old = candidate.data.get("source_ids", [])
            app.edit_draft(candidate, source_ids=list(dict.fromkeys([*old, *sources])))
        elif all(item.kind == "food" for item in result.drafts):
            app.record(
                "source_batch",
                job.id,
                {
                    "sources": list(sources),
                    "drafts": [item.id for item in result.drafts],
                },
            )
            for item in result.drafts:
                app.edit_draft(item, source_batch=job.id)
    if visible:
        notice = "\n".join(result.issues) or (
            f"Подготовлено записей: {len(result.drafts)}." if len(result.drafts) > 1 else None
        )
        back = state.get("back") or home(app)
        if result.drafts:
            app.show("draft", id=result.drafts[0].id, back=back, notice=notice, fresh=True)
            if only_drafts and sources:
                app.consume_sources(sources)
        else:
            show_state(app, back, error=notice, fresh=True)
    if not any(candidate.data.get("reservation") == reservation for candidate in result.drafts):
        app.release_food_reservation(reservation)


def finish_recognition(factory, settings, owner, key, result, label, attempt, *, notice=None):
    with factory.begin() as db:
        if result:
            from nutrium.beta import record_model_result

            record_model_result(db, key, attempt, result, now())
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or job.attempts != attempt or job.status != "running":
            return
        if not eligible(app, job) or job.data["mode"] != app.mode:
            app.release_food_reservation(job.data.get("reservation"))
            complete(job, "canceled")
            return
        draft = db.get(Draft, job.data["draft"]) if job.data["draft"] else None
        if (
            not draft
            or draft.owner != app.owner
            or draft.state != "open"
            or draft.version != job.data["version"]
        ):
            app.release_food_reservation(job.data.get("reservation"))
            complete(job, "canceled")
            return
        if result and result.retry and attempt < 3:
            defer(job, app.now, 2**attempt)
            return
        try:
            with db.begin_nested():
                if notice:
                    if label:
                        from nutrium.recognition import apply_label

                        apply_label(app, draft, label.pending())
                    app.edit_draft(
                        draft,
                        processing=False,
                        request_photos=[],
                        awaiting_label=True,
                        question=notice,
                    )
                    if operation_visible(app, job.data):
                        show_state(app, app.presentation.screen, fresh=True)
                else:
                    apply_recognition(
                        app,
                        job,
                        result.value
                        if result and isinstance(result.value, FoodRecognition)
                        else None,
                        label,
                    )
        except RuleError as error:
            recognition_failed(app, job, notice=str(error))
        except (ValidationError, ValueError) as error:
            recognition_failed(
                app, job, notice=str(error) if isinstance(error, RuleError) else None
            )
        complete(job)


async def rotate_processing(factory, settings, bot, owner, key, context):
    tick = 0
    message = None
    while True:
        await asyncio.sleep(3)
        with factory() as db:
            app, job = Diary.open(db, settings, owner, now()), db.get(Job, key)
            if not job or job.status != "running" or not eligible(app, job):
                return
            state = app.presentation.screen
            if job.kind == "profile":
                visible = state.get("name") == "onboard"
            elif job.kind == "recognize":
                visible = state.get("id") == job.data["draft"]
                draft = db.get(Draft, job.data["draft"])
                if not draft or draft.state != "open" or draft.version != job.data["version"]:
                    return
            else:
                visible = state.get("name") == "voice_status"
            current = state.get("_temporary_id")
            if (
                not visible
                or not current
                or current != app.presentation.message_id
                or state.get("_visible_revision") != app.presentation.revision
            ):
                continue
            tick = tick + 1 if message in (None, current) else 1
            message = current
            screen = waiting_screen(context, tick)
            screen.buttons = render(app, state).buttons
            chat, revision = app.chat, app.presentation.revision
        try:
            async with asyncio.timeout(3):
                await edit_waiting_message(bot, chat, message, revision, screen)
        except (TelegramAPIError, TimeoutError):
            # The next tick can recover from a transient edit failure. The job owns completion.
            continue


async def recognize(factory, settings, bot, owner, key):
    prepared = prepare_recognition(factory, settings, owner, key, for_lookup=True)
    if not prepared:
        return
    outcome = await recognize_input(factory, settings, bot, owner, key, prepared)
    if outcome:
        result, label, attempt, notice = outcome
        finish_recognition(factory, settings, owner, key, result, label, attempt, notice=notice)


async def recognize_input(factory, settings, bot, owner, key, prepared):
    data, payload, attempt = prepared
    photos = data["photo"] or []
    attachments = await asyncio.gather(*(fetch_image(bot, photo) for photo in photos))
    images = [image for image, _ in attachments if image is not None]
    new_count = data.get("new_photos", 0)
    codes = {code for _, code in attachments[-new_count:] if code} if new_count else set()
    barcode = data["barcode"]
    if (
        not barcode
        and len(codes) == 1
        and not data["text"]
        and not data.get("label_photo")
        and not payload.get("known_label")
    ):
        barcode = next(iter(codes))
    if barcode:
        label, status = await asyncio.to_thread(product_lookup, settings, barcode)
        log.info("Catalogue job=%s outcome=%s", key, status)
        if status == "found":
            return None, label, attempt, None
        if status == "invalid_barcode":
            reason = "Проверьте цифры штрихкода или пришлите фото таблицы пищевой ценности."
        else:
            lookup = {
                "missing": "в каталоге нет записи об этом товаре",
                "disabled": "поиск по каталогу отключён",
                "unavailable": "каталог сейчас не отвечает",
                "invalid": "каталог вернул некорректные данные",
                "incomplete": "в каталоге не хватает данных о пищевой ценности",
            }[status]
            reason = f"Штрихкод {barcode} распознан, но {lookup}. Пришлите фото таблицы пищевой ценности."
        return None, label, attempt, reason
    if new_count and any(image is None for image, _ in attachments[-new_count:]):
        return None, None, attempt, None
    # Product/catalog operations use no model reservation. Recheck the account before paid work.
    prepared = prepare_recognition(
        factory, settings, owner, key, reserve=bool(settings.polza_key.get_secret_value())
    )
    if not prepared:
        return
    data, payload, attempt = prepared
    history_count = len(attachments) - new_count
    payload["previous_images"] = sum(image is not None for image, _ in attachments[:history_count])
    result = await asyncio.to_thread(polza, settings, "food", payload, images)
    return result, None, attempt, None


def clear_profile_pending(app, job, *, use_local=False):
    answers = dict(app.account.questionnaire or {})
    if answers.get("_pending_key") == job.key:
        answers.pop("_pending_key")
        local = job.data.get("local", {}) if use_local else {}
        if local.get("activity"):
            for key in ("_edit_field", "_question", "_clarification_input"):
                answers.pop(key, None)
            app.account.questionnaire = validate_questionnaire(
                normalize_activity({**answers, **local}),
                app.today,
            )
            app.consume_sources(job.data.get("source_ids", ()))
            if app.presentation.screen.get("name") == "onboard":
                app.show("onboard")
            return
        app.account.questionnaire = answers
        if app.presentation.screen.get("name") == "onboard":
            app.show("onboard", notice="Не получилось разобрать ответ. Попробуйте ещё раз.")


def prepare_onboarding(factory, settings, owner, key):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or not eligible(app, job):
            if job:
                complete(job, "canceled")
            return None
        from nutrium.beta import prepare_model_call

        if not prepare_model_call(app, job, "profile"):
            clear_profile_pending(app, job, use_local=True)
            complete(job, "canceled")
            return None
        answers = app.account.questionnaire
        payload = {
            "requested": job.data["field"],
            "provided_fields": sorted(
                k for k, value in answers.items() if value is not None and not k.startswith("_")
            ),
            "known_activity": {
                field: answers[field]
                for field in sorted(ROUTINE_FIELDS - {"activity_summary"})
                if answers.get(field) is not None
            },
            "text": redact(job.data["text"]),
        }
        if answers.get("_clarification_input") and answers.get("_question"):
            payload["clarification"] = {
                "previous_input": redact(answers["_clarification_input"]),
                "question": answers["_question"],
            }
        return payload, job.attempts


def finish_onboarding(factory, settings, owner, key, result: Outcome, attempt):
    with factory.begin() as db:
        from nutrium.beta import record_model_result

        record_model_result(db, key, attempt, result, now())
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or job.status != "running" or job.attempts != attempt:
            return
        if not eligible(app, job):
            complete(job, "canceled")
            return
        updated = dict(app.account.questionnaire)
        updated.pop("_pending_key", None)
        local = job.data.get("local", {})
        extracted = result.value.model_dump(exclude_none=True) if result.value else {}
        question = safe_copy(extracted.pop("question", None))
        requested = job.data["field"]
        if requested == "activity":
            # Exact local observations take precedence. The model can improve the
            # category and fill facts the local parser could not recover.
            if local.get("training_kind") and extracted.get("training_sessions") == 0:
                extracted.pop("training_sessions")
            local_facts = {k: v for k, v in local.items() if k != "activity"}
            if (
                local_facts.get("training_kind") == "other"
                and extracted.get("training_kind")
                or extracted.get("training_kind") == "mixed"
                and extracted.get("training_label")
                and extracted.get("strength") is True
                and local_facts.get("strength") is True
            ):
                local_facts.pop("training_kind", None)
            if local_facts.get("training_sessions") == 0 and (
                extracted.get("training_sessions") or extracted.get("strength") is True
            ):
                for field in TRAINING_FIELDS:
                    local_facts.pop(field, None)
            extracted.update(local_facts)
            if extracted.get("strength") is True or extracted.get("training_kind") == "strength":
                if extracted.get("strength_sessions") == 0:
                    extracted.pop("strength_sessions")
                if extracted.get("training_sessions") == 0:
                    extracted.pop("training_sessions")
            category = (
                extracted.get("activity") or classify_routine(extracted) or local.get("activity")
            )
            if category:
                extracted.update(activity=category, activity_source="inferred")
            extracted.setdefault("activity_summary", redact(job.data["text"])[:400])
        else:
            extracted.update(local)
        if "zone" in extracted:
            try:
                parse_zone(extracted["zone"])
            except RuleError:
                extracted.pop("zone")
        requested_keys = (
            ROUTINE_FIELDS
            if requested == "activity"
            else (TRAINING_FIELDS if requested == "strength" else {requested})
        )
        extracted = {
            k: v for k, v in extracted.items() if k in requested_keys or updated.get(k) is None
        }
        if requested in extracted or (
            requested == "strength" and TRAINING_FIELDS & extracted.keys()
        ):
            updated.pop("_edit_field", None)
        if requested == "strength" and updated.get("training_sessions") not in (0, None):
            if extracted.get("training_sessions") == 0:
                extracted.pop("training_sessions")
            if extracted.get("training_kind") == "other" and updated.get("training_kind"):
                extracted.pop("training_kind")
        updated.update(extracted)
        normalize_activity(updated)
        if onboarding_step(app, updated)[2] != requested:
            updated.pop("_question", None)
            updated.pop("_clarification_input", None)
        elif question:
            updated["_question"] = question
            updated["_clarification_input"] = redact(job.data["text"])[:1200]
        if extracted and onboarding_step(app, updated)[2] != requested:
            app.consume_sources(job.data.get("source_ids", ()))
        app.account.questionnaire = validate_questionnaire(updated, app.today)
        if app.presentation.screen.get("name") == "onboard":
            app.show(
                "onboard",
                notice=None
                if result.value or local
                else "Продолжите анкету кнопками или введите значение вручную.",
            )
        complete(job)


def reminder(factory, settings, owner, key):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job:
            return
        data = job.data
        if eligible(app, job):
            current = app.day_at(app.now)
            schedule = app.account.settings.get(data["kind"], {})
            if (
                data["kind"] == "weight"
                and getattr(app, "can_weigh", True)
                and current.id == data["day"]
                and schedule.get("enabled")
                and schedule["since"] <= data["scheduled"]
                and not any(entry.kind == data["kind"] for entry in app.entries(current))
            ):
                message = "Пора записать вес."
                app.job(
                    "screen",
                    f"background:{job.id}",
                    {"background": {"name": "today", "notice": message, "reminder": data}},
                )
        complete(job)


def recognition_failed(app, job, *, notice=None):
    state = app.presentation.screen or home(app)
    draft_key = job.data.get("draft")
    draft = app.db.get(Draft, draft_key) if draft_key else None
    visible = operation_visible(app, job.data)
    if (
        draft
        and draft.state == "open"
        and draft.data.get("processing")
        and draft.version == job.data["version"]
    ):
        app.edit_draft(
            draft,
            processing=False,
            request_photos=[],
            reservation=draft.data.get("resolved_reservation"),
        )
        if job.data.get("initial"):
            app.cancel(draft)
    app.release_food_reservation(job.data.get("reservation"))
    if not eligible(app, job):
        return
    fallback = (
        "Не удалось прочитать этикетку. Пришлите чёткое фото всей таблицы пищевой ценности или запишите продукт вручную."
        if job.data.get("label_photo")
        else "Не удалось прочитать штрихкод. Введите его цифрами или пришлите фото этикетки."
        if job.data.get("barcode")
        else FALLBACK
    )
    if visible:
        if job.data.get("initial") and not job.data.get("barcode"):
            app.show(
                "food_reply",
                reply="error",
                text=notice or fallback,
                manual=bool(notice and notice.startswith("Лимит распознаваний")),
                fresh=True,
            )
            return
        target = state if draft and draft.state == "open" else state.get("back") or home(app)
        show_state(app, target, error=notice or fallback, fresh=True)


def crash_job(factory, settings, owner, key):
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not app or not job or job.status not in ("running", "sending"):
            return
        if job.status == "sending":
            repair_uncertain_passive(app, job)
            delivery_record(app, job, "uncertain")
            complete(job, "uncertain")
        elif job.attempts < 3:
            defer(job, app.now, 2**job.attempts)
        else:
            if job.kind == "mini_food":
                from nutrium.mini_recognition import current, fail

                fail(
                    app,
                    job,
                    current(app, job, job.attempts),
                    "Не удалось завершить распознавание. Попробуйте снова.",
                )
            elif job.kind == "recognize":
                recognition_failed(app, job)
            elif job.kind == "profile" and app:
                clear_profile_pending(app, job)
            elif job.kind == "voice":
                app.release_food_reservation(job.data.get("reservation"))
                if eligible(app, job):
                    show_state(
                        app,
                        app.presentation.screen["back"],
                        fresh=True,
                        error="Не удалось обработать голосовое сообщение. Попробуйте ещё раз.",
                    )
            complete(job, "failed")


async def send_export(factory, settings, bot, owner, key):
    from nutrium.beta import feedback_rows

    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or job.status != "sending":
            return
        if not eligible(app, job):
            complete(job, "canceled")
            return
        chat, attempt = app.chat, job.attempts
        payload = []
        exporting_account = job.kind == "data_export"
        account_data = app.export_data() if exporting_account else None
        for row in [] if exporting_account else feedback_rows(app):
            if row.id not in job.data["ids"]:
                continue
            payload.append(feedback_payload(row))

    limit = 16 * 1024 * 1024
    archive = BytesIO()
    if exporting_account:
        archive.write(json.dumps(account_data, ensure_ascii=False, indent=2).encode())
    else:
        await pack_feedback(bot, archive, payload, limit)

    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or job.status != "sending" or job.attempts != attempt:
            return
        if not eligible(app, job):
            complete(job, "canceled")
            return
        if any(not db.get(Record, item["id"]) for item, _ in payload):
            complete(job, "canceled")
            return
        old = app.presentation.message_id
    status, delay = "done", 0
    failure = None
    try:
        filename = "nutrium-data.json" if exporting_account else "nutrium-feedback.zip"
        caption = (
            "Ваши данные Nutrium"
            if exporting_account
            else "Отзывы участников. В архиве отмечены фото, которые не удалось добавить."
        )
        async with asyncio.timeout(90):
            await deactivate_keyboard(bot, chat, old)
            await bot.send_document(
                chat, BufferedInputFile(archive.getvalue(), filename=filename), caption=caption
            )
    except TelegramRetryAfter as error:
        status, delay, failure = "ready", error.retry_after + 1, telegram_failure(error)
    except (TelegramNetworkError, TelegramServerError, TimeoutError) as error:
        status, failure = "uncertain", telegram_failure(error)
    except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
        status, failure = "failed", telegram_failure(error)
    with factory.begin() as db:
        app = Diary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if app and job and job.status == "sending" and job.attempts == attempt:
            app.refresh_screen()
            delivery_diagnostic(app, job, job.kind, "retry" if delay else status, failure)
            if delay and attempt < 3:
                defer(job, app.now, delay)
            else:
                complete(job, "failed" if delay else status)


def feedback_payload(row):
    """Snapshot a feedback record, including legacy inline screenshots."""
    attachment = row.data.get("attachment") or {}
    old_photo = attachment.get("photo")
    photos = row.data.get("photos", []) or ([old_photo] if isinstance(old_photo, str) else [])
    images = row.data.get("miniapp_images", [])
    if row.data.get("screenshot"):
        images = [row.data["screenshot"], *images]
    return (
        {
            "id": row.id,
            "time": row.created.isoformat(),
            "text": row.data["text"],
            "context": row.data.get("context"),
            "media": [],
            "missing_media": 0,
        },
        photos + [{"miniapp_image": value} for value in images],
    )


async def pack_feedback(bot, archive, payload, limit):
    included_bytes = 0
    expires = asyncio.get_running_loop().time() + 45
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for item, photos in payload:
            for i, file_id in enumerate(photos):
                remaining = expires - asyncio.get_running_loop().time()
                if included_bytes >= limit or remaining <= 0:
                    item["missing_media"] += len(photos) - i
                    break
                try:
                    if isinstance(file_id, dict):
                        raw = base64.b64decode(file_id["miniapp_image"], validate=True)
                        if not raw.startswith(b"\xff\xd8"):
                            raw = None
                    elif bot is not None:
                        raw, _ = await asyncio.wait_for(
                            fetch_image(bot, file_id), timeout=remaining
                        )
                    else:
                        raw = None
                except (TelegramAPIError, TimeoutError, ValueError, binascii.Error):
                    raw = None
                if raw and included_bytes + len(raw) <= limit:
                    path = f"media/{item['id']}-{i + 1}.jpg"
                    bundle.writestr(path, raw)
                    item["media"].append(path)
                    included_bytes += len(raw)
                else:
                    item["missing_media"] += 1
        bundle.writestr(
            "feedback.json", json.dumps([item for item, _ in payload], ensure_ascii=False, indent=2)
        )


async def recognize_voice(factory, settings, bot, owner, key):
    from nutrium.beta import prepare_model_call, record_model_result
    from nutrium.controller import food_message, onboard_text, voice_followup_draft

    with factory.begin() as db:
        app, job = Diary.open(db, settings, owner, now()), db.get(Job, key)
        if not job or not eligible(app, job):
            if job:
                if app:
                    app.release_food_reservation(job.data.get("reservation"))
                complete(job, "canceled")
            return
        data, attempt = job.data, job.attempts

    result = None
    budget_exhausted = False
    try:
        audio = BoundedMedia(VOICE_MAX_BYTES)
        await bot.download(data["file"], destination=audio, timeout=15)
    except (TelegramAPIError, TimeoutError, OSError, ValueError):
        pass
    else:
        with factory.begin() as db:
            app, job = Diary.open(db, settings, owner, now()), db.get(Job, key)
            if not job or job.status != "running" or job.attempts != attempt:
                return
            if not eligible(app, job):
                if app:
                    app.release_food_reservation(job.data.get("reservation"))
                complete(job, "canceled")
                return
            if data["context"] != "onboard":
                back = app.presentation.screen["back"]
                draft = voice_followup_draft(app, back)
                reservation = job.data.get("reservation") or (
                    draft.data.get("reservation") if draft else None
                )
                try:
                    app.reserve_food(reservation or job.key)
                except RuleError as error:
                    app.show("food_reply", reply="error", text=str(error), manual=True, fresh=True)
                    complete(job, "canceled")
                    return
                job.data = data = {
                    **job.data,
                    "reservation": reservation or job.key,
                    "followup_draft": draft.id if draft and reservation else None,
                }
            budget_exhausted = not prepare_model_call(app, job, "voice")
        if not budget_exhausted:
            result = await asyncio.to_thread(transcribe, settings, audio.getvalue())

    with factory.begin() as db:
        if result:
            record_model_result(db, key, attempt, result, now())
        app, job = Diary.open(db, settings, owner, now()), db.get(Job, key)
        if not job or job.status != "running" or job.attempts != attempt:
            return
        if not eligible(app, job):
            if app:
                app.release_food_reservation(job.data.get("reservation"))
            complete(job, "canceled")
            return
        back = app.presentation.screen["back"]
        reservation = job.data.get("reservation")
        if result and result.value and not result.value.startswith("/"):
            app.source_ids = tuple(data["source_ids"])
            try:
                with db.begin_nested():
                    app.presentation.screen = {
                        **back,
                        "_visible_menu": "voice_status",
                        "_temporary_id": app.presentation.message_id,
                    }
                    revision = app.presentation.revision
                    if back["name"] == "onboard":
                        onboard_text(app, result.value, f"{job.key}:voice")
                    else:
                        food_message(app, back, result.value, None, f"{job.key}:voice")
                        state = app.presentation.screen
                        if state.get("name") == "draft" and revision != app.presentation.revision:
                            draft = app.owned(Draft, state["id"])
                            inherited = draft.data.get("reservation")
                            if inherited and inherited != reservation:
                                app.release_food_reservation(reservation)
                                reservation = inherited
                            elif (
                                job.data.get("followup_draft")
                                and job.data["followup_draft"] != draft.id
                            ):
                                # A new food task can start from an existing draft screen.
                                app.reserve_food(job.key)
                                reservation = job.key
                            if reservation:
                                recognition = db.scalar(
                                    select(Job).where(
                                        Job.owner == app.owner,
                                        Job.kind == "recognize",
                                        Job.key == f"{job.key}:voice",
                                    )
                                )
                                # Reservation bookkeeping does not change the draft version.
                                draft.data = {**draft.data, "reservation": reservation}
                                if recognition:
                                    recognition.data = {
                                        **recognition.data,
                                        "reservation": reservation,
                                    }
                                else:
                                    draft.data = {**draft.data, "resolved_reservation": reservation}
                    if revision == app.presentation.revision:
                        show_state(app, back, fresh=True)
            except (RuleError, ValidationError, ValueError) as error:
                detail = (
                    str(error)
                    if isinstance(error, RuleError)
                    else "Проверьте распознанное значение."
                )
                if detail.startswith("Лимит распознаваний"):
                    app.show("food_reply", reply="error", text=detail, manual=True, fresh=True)
                else:
                    show_state(app, back, error=detail, fresh=True)
        else:
            show_state(
                app,
                back,
                error=(
                    "Голосовой ввод временно недоступен. Напишите текст."
                    if budget_exhausted
                    else "Не удалось разобрать голосовое сообщение. Повторите запись или напишите текст."
                ),
                fresh=True,
            )
        app.release_food_reservation(job.data.get("reservation"))
        complete(job)


async def run_job(factory, settings, bot, key, owner):
    animation = None
    try:
        kind = await asyncio.to_thread(claim, factory, settings, key, owner)
        if kind in ("recognize", "profile", "voice"):
            with factory() as db:
                job = db.get(Job, key)
                context = (
                    "onboard"
                    if kind == "profile"
                    else job.data.get("context", "voice")
                    if kind == "voice"
                    else "edit"
                    if job.data["entry_mode"] in ("meal", "edit")
                    else "food"
                )
            animation = asyncio.create_task(
                rotate_processing(factory, settings, bot, owner, key, context)
            )
        if kind in ("screen", "completeness", "proposal", "report", "mini_survey_notice"):
            if settings.miniapp_url:
                from nutrium.mini_bot import notify

                await notify(factory, settings, bot, owner, key, now=now)
            else:
                await send_screen(factory, settings, bot, owner, key)
        elif kind == "screen_cleanup":
            await cleanup_screen(factory, settings, bot, owner, key)
        elif kind in ("feedback_export", "data_export"):
            await send_export(factory, settings, bot, owner, key)
        elif kind == "voice":
            await recognize_voice(factory, settings, bot, owner, key)
        elif kind == "recognize":
            await recognize(factory, settings, bot, owner, key)
        elif kind == "mini_voice":
            from nutrium.mini_recognition import run_voice

            await asyncio.to_thread(run_voice, factory, settings, owner, key)
        elif kind == "mini_food":
            from nutrium.mini_recognition import run as run_mini_food

            await asyncio.to_thread(run_mini_food, factory, settings, owner, key)
        elif kind == "profile":
            prepared = await asyncio.to_thread(prepare_onboarding, factory, settings, owner, key)
            if prepared:
                payload, attempt = prepared
                result = await asyncio.to_thread(polza, settings, "profile", payload)
                await asyncio.to_thread(
                    finish_onboarding, factory, settings, owner, key, result, attempt
                )
        elif kind == "reminder":
            await asyncio.to_thread(reminder, factory, settings, owner, key)
    except Exception as error:  # noqa: BLE001 - keep independent jobs recoverable
        log.error("Job failed (%s)", type(error).__name__)
        await asyncio.to_thread(crash_job, factory, settings, owner, key)
    finally:
        if animation is not None:
            animation.cancel()
            await asyncio.gather(animation, return_exceptions=True)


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

    # Matplotlib's first import/font initialization is expensive on the pilot VPS.
    # Warm it once, before any delivery job can use the renderer.
    def warm_charts():
        from nutrium.charts import warm_renderer

        warm_renderer()

    try:
        await asyncio.to_thread(warm_charts)
    except Exception as error:  # noqa: BLE001 - charts are optional to starting the worker
        log.warning("Chart renderer warm-up failed (%s)", type(error).__name__)
    async with Bot(settings.bot_token.get_secret_value()) as bot, asyncio.TaskGroup() as group:
        group.create_task(schedule(factory, settings))
        for delivery in (True, True, False, False):
            group.create_task(consume(factory, settings, bot, delivery=delivery))


def main():
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(Settings()))


if __name__ == "__main__":
    main()
