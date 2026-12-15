"""Telegram Mini App HTTP adapter. No client-supplied identity is trusted."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError, TimeoutError

from nutrium.application import AmbiguousDay
from nutrium.config import Settings
from nutrium.domain import RuleError
from nutrium.mini_service import day_info, execute
from nutrium.pilot_access import admitted, has_account
from nutrium.storage import sessions
from nutrium.telegram_identity import TelegramDiary

AUTH_TTL = 12 * 3600
ASSETS = Path(__file__).resolve().parent.parent / "webapp" / "dist"
log = logging.getLogger(__name__)


def authenticate(raw, token, now):
    if not token or not raw or len(raw) > 16384:
        raise ValueError("Invalid initialization")
    pairs = parse_qsl(raw, strict_parsing=True, keep_blank_values=True, max_num_fields=40)
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate fields")
    signature = values.pop("hash")
    message = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    expected = hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError("Invalid signature")
    elapsed = now.timestamp() - int(values["auth_date"])
    if not -30 <= elapsed <= AUTH_TTL:
        raise ValueError("Expired initialization")
    user = json.loads(values["user"])["id"]
    if type(user) is not int or not 0 < user < 2**63:
        raise ValueError("Invalid user")
    return user


def call(factory, settings, body, raw):
    now = datetime.now(UTC)
    try:
        user = authenticate(raw, settings.bot_token.get_secret_value(), now)
    except (ValueError, KeyError, TypeError):
        return 401, {"error": "Откройте Nutrium заново через Telegram."}
    try:
        with factory.begin() as db:
            action = body["action"]
            app = TelegramDiary.for_chat(db, settings, user, now, create=action == "bootstrap")
            if not app:
                return 403, {"error": "Доступ к тестированию не предоставлен."}
            if app.access() == "blocked" and action not in (
                "bootstrap",
                "export",
                "delete_account",
            ):
                return 403, {"error": "Доступ к тестированию не предоставлен."}
            if action != "bootstrap" and body.get("generation") != app.account.generation:
                return 409, {"error": "Данные аккаунта изменились. Откройте приложение заново."}
            try:
                result = execute(app, action, body.get("data", {}), body.get("operation"))
            except AmbiguousDay as error:
                # Date selection can materialize candidate days. Return their stable IDs
                # while the objects are attached and keep those days available for retry.
                return 409, {"error": str(error), "days": [day_info(day) for day in error.matches]}
            return 200, {"result": result, "generation": app.account.generation}
    except RuleError as error:
        return 400, {"error": str(error)}
    except (ValidationError, ValueError, TypeError, KeyError, OverflowError):
        return 400, {"error": "Проверьте заполненные данные."}


def create_app(settings, factory=None, assets=ASSETS):
    factory = factory or sessions(settings.database_url)

    @web.middleware
    async def unavailable(request, handler):
        try:
            return await handler(request)
        except (OperationalError, InterfaceError, TimeoutError) as error:
            log.warning("Database operation unavailable (%s)", type(error).__name__)
            return web.json_response(
                {"error": "Сервер временно недоступен. Попробуйте позже."},
                status=503,
                headers={"Cache-Control": "no-store"},
            )

    app = web.Application(client_max_size=140 * 1024 * 1024, middlewares=[unavailable])
    release = os.environ.get("NUTRIUM_RELEASE", "local")
    version = os.environ.get("NUTRIUM_VERSION", "unversioned")

    def health_status():
        try:
            settings.check_journal()
            html = (assets / "index.html").read_bytes()
            names = re.findall(rb'(?:src|href)="/assets/([^"]+)"', html)
            if not names or not all(
                (assets / "assets" / name.decode()).is_file() for name in names
            ):
                raise RuntimeError("Missing compiled assets")
            with factory.kw["bind"].connect() as connection:
                connection.execute(text("SELECT 1"))
                if connection.dialect.name == "postgresql":
                    from alembic.config import Config
                    from alembic.runtime.migration import MigrationContext
                    from alembic.script import ScriptDirectory

                    current = MigrationContext.configure(connection).get_current_heads()
                    expected = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
                    if set(current) != set(expected):
                        raise RuntimeError("Pending migrations")
            return {"ok": True, "release": release, "assets": hashlib.sha256(html).hexdigest()}
        except (OSError, RuntimeError, ValueError, SQLAlchemyError):
            return {"ok": False, "release": release}

    async def health(request):
        result = await asyncio.to_thread(health_status)
        return web.json_response(
            result, status=200 if result["ok"] else 503, headers={"Cache-Control": "no-store"}
        )

    async def api(request):
        raw = request.headers.get("X-Telegram-Init-Data", "")
        try:
            user = authenticate(raw, settings.bot_token.get_secret_value(), datetime.now(UTC))
        except (ValueError, KeyError, TypeError):
            return web.json_response(
                {"error": "Откройте Nutrium заново через Telegram."}, status=401
            )

        def has_access():
            with factory() as db:
                return admitted(db, settings, user) or has_account(db, user)

        if not await asyncio.to_thread(has_access):
            return web.json_response(
                {"error": "Доступ к тестированию не предоставлен."}, status=403
            )
        if request.content_type != "application/json":
            return web.json_response({"error": "Неверный формат запроса."}, status=415)
        try:
            body = await request.json()
        except (ValueError, TypeError):
            return web.json_response({"error": "Неверный запрос."}, status=400)
        if not isinstance(body, dict) or not isinstance(body.get("data", {}), dict):
            return web.json_response({"error": "Неверный запрос."}, status=400)
        status, response = await asyncio.to_thread(call, factory, settings, body, raw)
        return web.json_response(response, status=status, headers={"Cache-Control": "no-store"})

    async def index(request):
        return web.FileResponse(
            assets / "index.html",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Nutrium-Release": release,
            },
        )

    async def current_release(request):
        return web.json_response(
            {"release": release, "version": version}, headers={"Cache-Control": "no-store"}
        )

    app.router.add_post("/api", api)
    app.router.add_get("/health", health)
    app.router.add_get("/release", current_release)
    app.router.add_get("/", index)
    if (assets / "assets").is_dir():
        app.router.add_static("/assets", assets / "assets", show_index=False, follow_symlinks=False)
    return app


def main():
    settings = Settings()
    settings.check_deployment()
    web.run_app(create_app(settings), host="0.0.0.0", port=8080, access_log=None)


if __name__ == "__main__":
    main()
