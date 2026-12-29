"""Telegram launch and short notifications for the Mini App deployment."""

import asyncio
import logging
import os
from datetime import datetime, timedelta
from urllib.parse import urlencode

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    WebAppInfo,
)

log = logging.getLogger(__name__)


def launch_url(settings, destination=""):
    url = settings.miniapp_url.rstrip("/")
    params = {}
    release = os.environ.get("NUTRIUM_RELEASE", "")
    if release not in ("", "local", "unversioned"):
        params["release"] = release
    if destination:
        params["destination"] = destination
    return url + ("?" + urlencode(params) if params else "")


def launch_markup(settings, destination=""):
    if destination.startswith("report_"):
        label = "Посмотреть отчёт"
    elif destination.startswith("proposal_"):
        label = "Сравнить цели питания"
    else:
        label = {
            "food": "Записать еду",
            "survey": "Пройти опрос",
        }.get(destination, "Открыть Nutrium")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=label, web_app=WebAppInfo(url=launch_url(settings, destination))
                )
            ]
        ]
    )


async def run(settings):
    from nutrium.pilot_access import admitted, has_account
    from nutrium.storage import sessions

    settings.check_deployment()
    factory = sessions(settings.database_url)
    router = Router()

    def has_access(chat):
        with factory() as db:
            if admitted(db, settings, chat):
                return "admitted"
            return "former" if has_account(db, chat) else "denied"

    @router.message(F.chat.type == "private")
    async def launch(message):
        access = await asyncio.to_thread(has_access, message.chat.id)
        if access == "denied":
            await message.answer("Доступ к тестированию не предоставлен.")
            return
        if access == "former":
            await message.answer(
                "Доступ к тестированию закрыт. В Nutrium можно скачать свои данные или удалить аккаунт.",
                reply_markup=launch_markup(settings),
            )
            return
        command = (message.text or "").split(maxsplit=1)
        text = (
            "Ваш дневник питания Nutrium."
            if command and command[0].split("@", 1)[0] == "/start"
            else "Записывайте еду и просматривайте дневник в приложении."
        )
        if message.photo:
            text = "Чтобы записать еду, добавьте фотографию в приложении Nutrium."
        await message.answer(
            text, reply_markup=launch_markup(settings, "food" if message.photo else "")
        )

    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    async with Bot(settings.bot_token.get_secret_value()) as bot:
        try:
            await bot.set_my_commands(
                [BotCommand(command="start", description="Открыть Nutrium")],
                scope=BotCommandScopeAllPrivateChats(),
            )
        except TelegramAPIError as error:
            log.warning("Telegram command registration failed (%s)", type(error).__name__)
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Nutrium", web_app=WebAppInfo(url=launch_url(settings))
            )
        )
        await dispatcher.start_polling(bot, allowed_updates=["message"])


async def notify(factory, settings, bot, owner, key, *, now):
    """Use immutable report and versioned proposal records; do not render a chat screen."""
    from nutrium.scheduling import weight_gap
    from nutrium.storage import Draft, Job, Record
    from nutrium.telegram_identity import TelegramDiary
    from nutrium.worker import eligible

    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or not app or job.status != "sending":
            return
        destination = ""
        text = None
        report_id = None
        if eligible(app, job):
            if job.kind == "mini_survey_notice":
                destination = "survey"
                text = (
                    "Вы уже неделю тестируете Nutrium. Помогите нам улучшить приложение — пройдите опрос."
                    if job.data.get("initial")
                    else "Помогите улучшить Nutrium — пройдите или продолжите опрос."
                ) + " Около 30 вопросов, 15–20 минут. Ответы сохраняются, можно продолжить позже."
            elif job.kind == "report":
                row = db.get(Record, job.data.get("id"))
                if (
                    row
                    and row.owner == owner
                    and app.weight_recording
                    and not app.age_review_pending
                    and app.mode != "tracker"
                    and app.config_at(app.now).id == job.data.get("clock")
                    and app.account.settings.get("report", {}).get("period")
                    and app.now - job.created < timedelta(days=1)
                ):
                    report_id = row.id
                    period = row.data.get("period")
                    text = (
                        "Отчёт за неделю готов."
                        if period == 7
                        else "Отчёт за две недели готов."
                        if period == 14
                        else "Ваш отчёт готов."
                    )
                    destination = f"report_{row.id}"
            elif job.kind == "proposal":
                row = db.get(Draft, job.data.get("draft"))
                if (
                    row
                    and row.owner == owner
                    and row.state == "open"
                    and app.proposal_valid(row.data)
                ):
                    text = (
                        "Судя по динамике веса, вы достигли цели. "
                        "Nutrium предлагает перейти к поддержанию веса."
                        if row.data.get("goal_profile")
                        else "Nutrium уточнил оценку расхода энергии и предлагает обновить цели питания."
                    ) + " Изменения вступят в силу только после вашего подтверждения."
                    destination = f"proposal_{row.id}"
            elif job.kind in ("reminder", "screen"):
                # Older builds queued weight notifications as screen jobs.
                reminder = (
                    job.data
                    if job.kind == "reminder"
                    else job.data.get("background", {}).get("reminder")
                )
                if (
                    reminder
                    and app.can_weigh
                    and app.day_at(app.now).id == reminder.get("day")
                    and app.config_at(app.now).id == reminder.get("clock")
                    and app.now < datetime.fromisoformat(reminder["scheduled"]) + timedelta(hours=1)
                    and not any(e.kind == "weight" for e in app.entries(app.day_at(app.now)))
                ):
                    if reminder["kind"] == "weight_gap" and weight_gap(app) == reminder.get("gap"):
                        text = (
                            "В дневнике нет записей веса за последние три дня. "
                            "Записи о весе и питании помогают Nutrium уточнять оценку расхода энергии."
                        )
                    elif reminder["kind"] == "weight":
                        schedule = app.account.settings.get("weight", {})
                        if (
                            schedule.get("enabled")
                            and schedule.get("since", "") <= reminder["scheduled"]
                        ):
                            text = "Не забудьте записать вес."
        if text and job.kind in ("reminder", "screen"):
            destination = "weight"
        if not text:
            job.status, job.data = "canceled", {}
            return
        chat, attempt, generation = app.chat, job.attempts, app.account.generation
    await bot.send_message(chat, text, reply_markup=launch_markup(settings, destination))
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if (
            app
            and job
            and job.status == "sending"
            and job.attempts == attempt
            and app.account.generation == generation
        ):
            job.status, job.data = "done", {}
            if report_id and (row := db.get(Record, report_id)):
                row.data = {**row.data, "delivered": True, "delivery": "delivered"}


def main():
    from nutrium.config import Settings

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(Settings()))


if __name__ == "__main__":
    main()
