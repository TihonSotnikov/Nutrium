"""Isolated synthetic browser server; never load the checkout's .env."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from aiohttp import web

from nutrium import miniapp
from nutrium.admin_panel import password_verifier
from nutrium.config import Settings
from nutrium.miniapp import create_app
from nutrium.storage import Base, sessions
from webapp.tests.audit_fixture import EXPIRED, seed_audit

with TemporaryDirectory(prefix="nutrium-browser-") as path:
    # Optional dedicated disposable PostgreSQL database for production-locking tests.
    postgres = os.environ.get("NUTRIUM_BROWSER_POSTGRES")
    original_call = miniapp.call
    if not postgres:
        # SQLite does not implement the production advisory lock. Serialize fixture
        # requests rather than introducing a SQLite-only race in browser tests.
        lock = Lock()

        def serialized_call(*args, **kwargs):
            with lock:
                return original_call(*args, **kwargs)

        original = serialized_call
    else:
        original = original_call
    settings = Settings(
        _env_file=None,
        database_url=postgres or f"sqlite:///{path}/test.db",
        synthetic=True,
        test_telegram_token="123456:browser-fixture",
        telegram_token="",
        allowlist="70123,70124,70125,70126,70127,70128,70129,70130,70131,70132,70133,70134,70135,70136,70137,70138,70139,70140,70141,70142,70143,70144,70145,70146,70147,70148,70149,70150,70151,70152,70153,70154,70155,70156,70157,70158,70159,70160,70161,70162,70163,70164,70165,70166",
        admin_ids="70123,70129",
        admin_password_verifier=password_verifier("123456789", b"browser-fixture-salt"),
        polza_key="",
        catalog_enabled=False,
        deletion_journal="",
        deletion_secret="",
    )
    factory = sessions(settings.database_url)
    from sqlalchemy import inspect

    if inspect(factory.kw["bind"]).get_table_names():
        raise RuntimeError("Browser fixture requires an empty disposable database")
    if postgres:
        # Run the production migrations against the fresh fixture database. The
        # migration process runs outside the checkout so Settings cannot load .env.
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[2]
        config_path = Path(path) / "alembic.ini"
        config_path.write_text("[alembic]\nscript_location = " + str(root / "migrations") + "\n")
        subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config_path), "upgrade", "head"],
            cwd=path,
            env={**os.environ, "DATABASE_URL": postgres, "PYTHONPATH": str(root)},
            check=True,
        )
    else:
        Base.metadata.create_all(factory.kw["bind"])
    seed_audit(factory, settings)
    from datetime import UTC, datetime

    def audit_call(factory, settings, body, raw):
        try:
            chat = miniapp.authenticate(
                raw, settings.bot_token.get_secret_value(), datetime.now(UTC)
            )
        except (ValueError, KeyError, TypeError):
            chat = None
        if body.get("action") == "test_seed_history" and chat == 70124:
            from nutrium.presentation import TelegramDiary
            from validation.round03_fixture import load

            with factory.begin() as db:
                app = TelegramDiary.for_chat(db, settings, chat, datetime.now(UTC))
                if not app or body.get("generation") != app.account.generation:
                    return 409, {"error": "Invalid fixture generation"}
                return 200, {"result": load(app), "generation": app.account.generation}
        if chat == EXPIRED:
            settings = settings.model_copy(update={"pilot": False})
        return original(factory, settings, body, raw)

    miniapp.call = audit_call
    web.run_app(
        create_app(
            settings,
            factory,
            Path(__file__).resolve().parents[1]
            / os.environ.get("NUTRIUM_BROWSER_DIST", "dist-test"),
        ),
        host="127.0.0.1",
        port=int(os.environ.get("NUTRIUM_BROWSER_PORT", "18734")),
        access_log=None,
        print=None,
    )
