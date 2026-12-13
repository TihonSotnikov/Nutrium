"""Telegram polling and the Rich Message transport."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from re import IGNORECASE, search, sub

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNotFound,
)
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputRichMessage,
    InputRichMessageMedia,
    LinkPreviewOptions,
    Message,
    Update,
)
from sqlalchemy.exc import SQLAlchemyError

from nutrium.config import Settings
from nutrium.controller import command_name, handle_event
from nutrium.screens import NutritionBlock, Screen
from nutrium.storage import sessions

log = logging.getLogger(__name__)


def encode_callback(revision, action):
    value = f"{revision}~{action}"
    return value if len(value.encode("utf-8")) <= 64 else None


@dataclass(frozen=True)
class RecoveryDelivery:
    message_id: int
    failure: dict


def recovery_menu(*, feedback=False):
    buttons = [[("На главную", "recover")]]
    if feedback:
        buttons.append([("🛠️ Отзыв о боте 🛠️", "feedback")])
    return Screen(
        "Не удалось показать экран. Отправьте описание еды или фото, "
        "чтобы продолжить, или нажмите «На главную».",
        buttons,
        title="Nutrium",
    )


def example_markup(line):
    marker = search(r"\bнапример\b", line, IGNORECASE)
    if marker is None:
        return escape(line)
    return f"{escape(line[: marker.start()])}<i>{escape(line[marker.start() :])}</i>"


def rich(screen, revision=None):
    def paragraphs(text):
        return [
            "<p>" + "<br>".join(map(example_markup, paragraph.splitlines())) + "</p>"
            for paragraph in text.strip().split("\n\n")
            if paragraph.strip()
        ]

    def link(label, url):
        return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'

    def metrics(block):
        result = []
        if block.value:
            bar = f" <code>{escape(block.bar)}</code>" if block.bar else ""
            result.append(f"<h1>{escape(block.value)}{bar}</h1>")
        if block.macros:
            cells = []
            for name, value, bar in block.macros:
                contents = f"{escape(name)}<br>{escape(value).replace(' ', '&#160;')}"
                if bar:
                    contents += f"<br><code>{escape(bar)}</code>"
                cells.append(f'<td align="center">{contents}</td>')
            result.append("<table compact><tr>" + "".join(cells) + "</tr></table>")
        return result

    media = None
    media_block = None
    if screen.image or screen.photo_id:
        source = (
            BufferedInputFile(screen.image, filename="nutrium.png")
            if screen.image
            else screen.photo_id
        )
        media = [InputRichMessageMedia(id="chart", media=InputMediaPhoto(media=source))]
        alt = escape(screen.image_alt or "Изображение")
        media_block = f'<img src="tg://photo?id=chart" alt="{alt}">'

    blocks = []
    if screen.title:
        space = "<br>&#160;" if screen.compact_date else ""
        blocks.append(f"<h3>{escape(screen.title)}{space}</h3>")
    if screen.hero:
        blocks.append(f"<h1>{escape(screen.hero)}</h1>")
    if screen.subtitle:
        blocks.append(f"<p><i>{escape(screen.subtitle)}</i></p>")
    if media_block and screen.image_first:
        blocks.append(media_block)
    if screen.error:
        blocks.append("<p><b>Проверьте ввод</b></p>")
        blocks.extend(paragraphs(screen.error))
    if screen.notice:
        blocks.extend(paragraphs(screen.notice))
    if screen.lead:
        if screen.title and len(blocks) == 1 and screen.title.startswith("Записано ·"):
            blocks[:] = [f"<p><b>{escape(screen.title)}</b><br>{escape(screen.lead)}</p>"]
        else:
            blocks.extend(paragraphs(screen.lead))
    blocks.extend(metrics(NutritionBlock(screen.value, screen.macros, screen.bar)))
    if screen.emphasis:
        level = "h4" if screen.value else "h1"
        blocks.append(f"<{level}>{example_markup(screen.emphasis)}</{level}>")
    blocks.extend(paragraphs(screen.text))
    for heading, body in screen.sections:
        if heading:
            blocks.append(f"<h4>{escape(heading)}</h4>")
        blocks.extend(metrics(body) if isinstance(body, NutritionBlock) else paragraphs(body))
    if screen.closing:
        blocks.extend(paragraphs(screen.closing))
    if screen.hint:
        blocks.extend(
            f"<p><i>{'<br>'.join(map(escape, part.splitlines()))}</i></p>"
            for part in screen.hint.split("\n\n")
            if part.strip()
        )
    if screen.references:
        blocks.append("<details><summary>Научная основа</summary>")
        for heading, body, links in screen.references:
            blocks.append(f"<p><b>{escape(heading)}</b><br>{escape(body)}</p>")
            blocks.extend(f"<p>{link(label, url)}</p>" for label, url in links)
        blocks.append("</details>")
    blocks.extend(f"<p>{link(label, url)}</p>" for label, url in screen.links)
    if revision is not None:
        blocks.extend(
            '<p><tg-button type="callback_data" style="link" '
            f'data="{escape(data, quote=True)}">{escape(label)}</tg-button></p>'
            for label, action in screen.action_links
            if (data := encode_callback(revision, action))
        )
    if media_block and not screen.image_first:
        blocks.append(media_block)
    if (
        not media
        and not screen.sections
        and not screen.macros
        and not screen.references
        and len([line for line in screen.plain_text().splitlines() if line.strip()]) == 2
    ):
        lines = [sub(r"</?p>", "", sub(r"<(/?)h[1-6]>", r"<\1b>", block)) for block in blocks]
        blocks = ["<p>" + "<br>".join(lines) + "</p>"]
    return InputRichMessage(html="".join(blocks), media=media, skip_entity_detection=True)


def keyboard(screen, revision, *, rich_links=False, styles=True):
    rows = screen.buttons
    if not rich_links:
        rows = [*rows, *[[(label, action)] for label, action in screen.action_links]]
    encoded = []
    for row in rows:
        buttons = [
            InlineKeyboardButton(
                text=label[:64],
                callback_data=data,
                style=screen.styles.get(action) if styles else None,
            )
            for label, action in row
            if (data := encode_callback(revision, action))
        ]
        if buttons:
            encoded.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=encoded) if encoded else None


async def deliver(
    bot,
    owner,
    previous,
    revision,
    screen,
    *,
    fresh=False,
    notify=False,
    standard=False,
    recovery=None,
):
    if standard:
        return (
            await deliver_standard(bot, owner, screen, keyboard(screen, revision), notify=notify)
        ).message_id
    try:
        message = rich(screen, revision)
        markup = keyboard(screen, revision, rich_links=True)
    except (ValueError, TypeError, AttributeError, KeyError) as error:
        if recovery is None:
            raise
        sent = await deliver_standard(
            bot, owner, recovery, keyboard(recovery, revision, styles=False), notify=notify
        )
        return RecoveryDelivery(
            sent.message_id, {"reason": "serialization_error", "exception": type(error).__name__}
        )
    if previous and not fresh and not standard:
        try:
            await bot.edit_message_text(
                chat_id=owner, message_id=previous, rich_message=message, reply_markup=markup
            )
            return previous
        except (TelegramBadRequest, TelegramNotFound) as error:
            if "message is not modified" in error.message.lower():
                return previous
            log.info("Telegram screen edit rejected: %s", telegram_failure(error))
    try:
        sent = await bot.send_rich_message(
            chat_id=owner,
            rich_message=message,
            reply_markup=markup,
            protect_content=True,
            disable_notification=not notify,
        )
    except (TelegramBadRequest, TelegramNotFound) as error:
        log.info("Telegram Rich Message rejected: %s", telegram_failure(error))
        try:
            sent = await deliver_standard(
                bot, owner, screen, keyboard(screen, revision, styles=False), notify=notify
            )
        except TelegramBadRequest as fallback:
            log.warning("Telegram standard screen rejected: %s", telegram_failure(fallback))
            if recovery is None:
                raise
            sent = await deliver_standard(
                bot, owner, recovery, keyboard(recovery, revision, styles=False), notify=notify
            )
            return RecoveryDelivery(sent.message_id, telegram_failure(fallback))
    return sent.message_id


async def edit_waiting_message(bot, owner, message_id, revision, screen):
    markup = keyboard(screen, revision)
    try:
        await bot.edit_message_text(
            chat_id=owner, message_id=message_id, rich_message=rich(screen), reply_markup=markup
        )
    except TelegramBadRequest as error:
        if "not modified" not in error.message.lower():
            text, formatting = standard_text(screen)
            await bot.edit_message_text(
                chat_id=owner, message_id=message_id, text=text, reply_markup=markup, **formatting
            )


def standard_text(screen, *, image_alt=False):
    """Use ordinary Telegram entities for the same examples and hints as Rich Messages."""
    text = screen.plain_text() or "Nutrium"
    alt = f"\n{screen.image_alt}" if image_alt and screen.image_alt else ""
    text += alt
    safe_text = text.encode("utf-16-le")[:8000].decode("utf-16-le", errors="ignore")
    if safe_text != text:
        safe_text += "\n… Откройте раздел через /start, чтобы продолжить."
        formatted = "\n".join(map(example_markup, safe_text.split("\n")))
    else:
        formatted = screen.plain_text(
            format_block=lambda block, italic: (
                f"<i>{escape(block)}</i>"
                if italic
                else "\n".join(map(example_markup, block.split("\n")))
            )
        ) + escape(alt)
    if "<i>" in formatted:
        return formatted, {"parse_mode": "HTML"}
    return safe_text, {}


async def deliver_standard(bot, owner, screen, markup, *, notify):
    text = screen.plain_text() or "Nutrium"
    options = {
        "chat_id": owner,
        "reply_markup": markup,
        "protect_content": True,
        "disable_notification": not notify,
    }
    if (screen.image or screen.photo_id) and len(text.encode("utf-16-le")) <= 2048:
        source = (
            BufferedInputFile(screen.image, filename="chart.png")
            if screen.image
            else screen.photo_id
        )
        try:
            caption, formatting = standard_text(screen)
            return await bot.send_photo(photo=source, caption=caption, **options, **formatting)
        except TelegramBadRequest as error:
            log.info("Telegram fallback media rejected: %s", telegram_failure(error))
    safe_text, formatting = standard_text(screen, image_alt=True)
    return await bot.send_message(
        text=safe_text,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
        **options,
        **formatting,
    )


def telegram_failure(error):
    """Stable transport diagnostics without Telegram's raw text or request parameters."""
    message = getattr(error, "message", "").casefold()
    reason = next(
        (
            code
            for fragment, code in (
                ("not enough rights", "permission"),
                ("blocked", "blocked"),
                ("not found", "missing_message"),
                ("not modified", "unchanged"),
                ("can't parse", "invalid_format"),
                ("button_data_invalid", "invalid_button_data"),
                ("reply markup", "invalid_keyboard"),
                ("reply_markup", "invalid_keyboard"),
                ("can't send", "send_restricted"),
                ("can't be converted", "invalid_edit"),
                ("can't be edited", "edit_restricted"),
                ("chat not found", "missing_chat"),
                ("chat_write_forbidden", "send_restricted"),
                ("message text is empty", "empty_text"),
                ("too long", "too_long"),
                ("can't be deleted", "delete_restricted"),
            )
            if fragment in message
        ),
        "other",
    )
    method = getattr(getattr(error, "method", None), "__api_method__", None)
    return {"method": method, "exception": type(error).__name__, "reason": reason}


async def deactivate_keyboard(bot, chat, message_id):
    if message_id is None:
        return
    try:
        await bot.edit_message_reply_markup(chat_id=chat, message_id=message_id)
    except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
        failure = telegram_failure(error)
        if failure["reason"] not in ("unchanged", "missing_message"):
            log.info("Telegram keyboard removal before replacement: %s", failure)
            await remove_old(bot, chat, message_id, controls=False)


async def remove_old(bot, owner, previous, *, controls=True):
    if previous:
        try:
            await bot.delete_message(owner, previous)
        except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
            if telegram_failure(error)["reason"] == "missing_message":
                return None
            if not controls:
                return telegram_failure(error)
            try:
                await bot.edit_message_reply_markup(chat_id=owner, message_id=previous)
            except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound) as error:
                failure = telegram_failure(error)
                if failure["reason"] not in ("unchanged", "missing_message"):
                    return failure
    return None


async def run(settings):
    settings.check_deployment()
    if settings.miniapp_url:
        from nutrium.mini_bot import run as run_miniapp

        return await run_miniapp(settings)
    factory = sessions(settings.database_url)
    bot = Bot(settings.bot_token.get_secret_value())
    router = Router()
    albums = {}
    active_albums = {}

    async def process_messages(updates):
        updates.sort(key=lambda item: item[0])
        first_id, first_message = updates[0]
        chat = first_message.chat.id
        raw = "\n".join(
            dict.fromkeys(
                message.text or message.caption
                for _, message in updates
                if message.text or message.caption
            )
        )
        photos = [message.photo[-1].file_id for _, message in updates if message.photo]
        photo = photos[0] if len(photos) == 1 else photos or None
        voice = first_message.voice
        if not raw and not photo and not voice:
            return
        command = command_name(raw) if not photo and not voice else None
        status = await asyncio.to_thread(
            handle_event,
            factory,
            settings,
            chat,
            first_id,
            datetime.now(UTC),
            raw=raw,
            photo=photo,
            source_ids=[message.message_id for _, message in updates],
            voice={"file": voice.file_id, "duration": voice.duration, "size": voice.file_size}
            if voice
            else None,
        )
        log.debug("Handled Telegram message update=%s result=%s", first_id, status)
        if status == "unknown" and command in ("/start", "/menu", "/help"):
            await deliver(
                bot,
                chat,
                None,
                0,
                Screen(
                    "Сейчас Nutrium доступен участникам закрытого пилота.",
                    title="Доступ к Nutrium",
                ),
            )

    async def deliver_album(key, updates):
        try:
            await process_messages(updates)
        except (SQLAlchemyError, TelegramAPIError, TimeoutError) as error:
            log.error("Telegram album failed (%s)", type(error).__name__)
            try:
                await deliver(
                    bot,
                    key[0],
                    None,
                    0,
                    Screen("Попробуйте отправить фото ещё раз или откройте /menu."),
                )
            except (TelegramAPIError, TimeoutError):
                log.info("Could not deliver album recovery guidance")

    async def finish_album(key):
        await asyncio.sleep(0.4)
        updates, _ = albums.pop(key)
        active_albums[key[0]] = asyncio.current_task()
        try:
            await deliver_album(key, updates)
        finally:
            active_albums.pop(key[0], None)

    async def flush_albums(chat, *, keep=None):
        if active := active_albums.get(chat):
            await active
        for key in tuple(albums):
            if key[0] == chat and key != keep:
                updates, timer = albums.pop(key)
                timer.cancel()
                await deliver_album(key, updates)

    @router.message(F.chat.type == "private")
    async def on_message(message: Message, event_update: Update):
        if not message.media_group_id or not message.photo:
            await flush_albums(message.chat.id)
            await process_messages([(event_update.update_id, message)])
            return
        key = (message.chat.id, message.media_group_id)
        await flush_albums(message.chat.id, keep=key)
        previous = albums.get(key)
        updates = previous[0] if previous else []
        if previous:
            previous[1].cancel()
        if all(update_id != event_update.update_id for update_id, _ in updates):
            updates.append((event_update.update_id, message))
        albums[key] = (updates, asyncio.create_task(finish_album(key)))

    @router.callback_query(F.message.chat.type == "private", F.data)
    async def on_callback(query: CallbackQuery, event_update: Update):
        owner = query.from_user.id
        if query.message.chat.id != owner:
            await query.answer("Экран недоступен.")
            return
        bot_message = (
            isinstance(query.message, Message)
            and query.message.from_user is not None
            and query.message.from_user.id == bot.id
        )
        try:
            await query.answer()
        except TelegramAPIError:
            log.info("Could not acknowledge a Telegram callback")
        await flush_albums(owner)
        status = await asyncio.to_thread(
            handle_event,
            factory,
            settings,
            owner,
            event_update.update_id,
            datetime.now(UTC),
            callback_data=query.data,
            message_id=query.message.message_id,
            bot_message=bot_message,
        )
        if status == "deleted" or status == "unknown" and bot_message:
            screen = (
                Screen(
                    "Чтобы убрать сообщения Nutrium, удалите чат в Telegram.",
                    title="Аккаунт удалён",
                )
                if status == "deleted"
                else Screen("Чтобы открыть Nutrium, отправьте /start.", title="Экран устарел")
            )
            await deliver(bot, owner, None, 0, screen)
            try:
                await remove_old(bot, owner, query.message.message_id)
            except (TelegramAPIError, TimeoutError):
                log.info("Telegram could not remove an inactive menu")

    @router.callback_query()
    async def on_unavailable_callback(query: CallbackQuery):
        await query.answer("Экран недоступен. Откройте /menu в личном чате с Nutrium.")

    @router.error()
    async def on_error(event: ErrorEvent):
        log.error("Telegram update failed (%s)", type(event.exception).__name__)

    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    try:
        try:
            await bot.set_my_commands(
                [BotCommand(command="start", description="Главное меню")],
                scope=BotCommandScopeAllPrivateChats(),
            )
        except TelegramAPIError as error:
            log.warning("Telegram command registration failed: %s", telegram_failure(error))
        await dispatcher.start_polling(
            bot, handle_as_tasks=False, allowed_updates=["message", "callback_query"]
        )
    finally:
        pending = [*(task for _, task in albums.values()), *active_albums.values()]
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def main():
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(Settings()))


if __name__ == "__main__":
    main()
