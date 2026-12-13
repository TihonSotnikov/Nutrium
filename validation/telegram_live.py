"""Opt-in Bot API smoke test using only generated synthetic payloads and an isolated DB.

This verifies Telegram acceptance, not mobile-client visual layout. Send only to an
explicitly selected allowlisted administrator. No production database is opened.
"""

import argparse
import asyncio
import os
from time import perf_counter

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from nutrium.config import Settings
from nutrium.presentation import TelegramDiary
from nutrium.storage import Base, sessions
from nutrium.telegram import keyboard, recovery_menu, rich, standard_text, telegram_failure
from validation.telegram_payloads import NOW, cases


async def check(chat):
    settings = Settings()
    if str(chat) not in settings.administrator_ids or chat not in settings.allowed_ids:
        raise ValueError("An explicitly selected allowlisted administrator is required.")
    config = Settings(
        _env_file=None, synthetic=True, allowlist="818", admin_ids="818", polza_key="fixture"
    )
    factory = sessions("sqlite:///:memory:")
    Base.metadata.create_all(factory.kw["bind"])
    with factory.begin() as db:
        diary = TelegramDiary.synthetic_account(db, config, 818, NOW)
        wanted = {
            "start",
            "today",
            "today-partial",
            "today-near",
            "today-exact",
            "today-over",
            "today-large",
            "form-weight",
            "food-preview",
            "food-saved",
            "kcal-chart",
            "saved-dish-detail",
        }
        screens = [(name, screen) for name, screen in cases(diary) if name in wanted]
    assert {name for name, _ in screens} == wanted
    messages = []
    failed = []
    async with Bot(settings.bot_token.get_secret_value()) as bot:
        print("Bot API identity:", (await bot.get_me()).username, flush=True)
        try:
            intro = await bot.send_message(
                chat,
                "Синтетическая проверка интерфейса Nutrium. Записи в рабочую базу не создаются.",
                disable_notification=True,
            )
            messages.append(intro.message_id)
            for name, screen in screens:
                try:
                    before = perf_counter()
                    markup = keyboard(screen, 999999999, rich_links=True)
                    msg = await bot.send_rich_message(
                        chat_id=chat,
                        rich_message=rich(screen, 999999999),
                        reply_markup=markup,
                        protect_content=True,
                        disable_notification=True,
                    )
                    messages.append(msg.message_id)
                    print(
                        name, "accepted", round((perf_counter() - before) * 1000), "ms", flush=True
                    )
                except TelegramAPIError as error:
                    failed.append(name)
                    print(name, "rejected", telegram_failure(error), flush=True)
                await asyncio.sleep(0.7)
            screen = recovery_menu(feedback=True)
            text, formatting = standard_text(screen)
            msg = await bot.send_message(
                chat,
                text,
                reply_markup=keyboard(screen, 999999999),
                protect_content=True,
                disable_notification=True,
                **formatting,
            )
            messages.append(msg.message_id)
            print("plain recovery accepted", flush=True)
        finally:
            removed = 0
            for message in messages:
                try:
                    removed += bool(await bot.delete_message(chat, message))
                except TelegramAPIError as error:
                    print("cleanup failed", telegram_failure(error), flush=True)
            print("synthetic messages removed", removed, "/", len(messages), flush=True)
    if failed or removed != len(messages):
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live or not os.getenv("NUTRIUM_VALIDATION_CHAT"):
        parser.error("The live check requires --live and NUTRIUM_VALIDATION_CHAT.")
    asyncio.run(check(int(os.environ["NUTRIUM_VALIDATION_CHAT"])))


if __name__ == "__main__":
    main()
