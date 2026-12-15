"""Loopback-only laboratory. All accounts, credentials and data are disposable."""

import asyncio
import hashlib
import hmac
import json
import secrets
import signal
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from aiohttp import web

from nutrium import miniapp
from nutrium.config import Settings
from nutrium.storage import Base, sessions
from webapp.lab.fixtures import MAINS, food, seed

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "webapp" / "dist-lab"
FILES = Path(__file__).resolve().parent
PORT = 18750
DESIGNS = "ABCD"
SCENARIOS = {
    "new",
    "onboarding",
    "empty",
    "diary",
    "stats",
    "settings",
    "food",
    "weight",
    "survey",
    "restricted",
}
NETWORKS = {"normal", "slow", "offline", "error"}
RECOGNITION = {"success", "error", "slow"}


def input_stamp(paths):
    """Local freshness evidence; not a production release fingerprint."""
    result = []
    for path in sorted(set(paths)):
        stat = path.stat()
        result.append((path, stat.st_mtime_ns, stat.st_size))
    return result


def backend_inputs(root):
    return input_stamp(
        [
            root / "pyproject.toml",
            root / "uv.lock",
            root / "webapp/package-lock.json",
            root / "webapp/package.json",
        ]
        + list((root / "nutrium").rglob("*.py"))
        + list((root / "webapp/lab").glob("*.py"))
    )


def build_status(root, assets, loaded_backend):
    index = assets / "index.html"
    built = index.stat()
    front = root / "webapp"
    source = front / "src"
    inputs = input_stamp(
        [front / "index.html", front / "vite.config.ts", front / "tsconfig.json", source]
        + [p for p in source.rglob("*") if "tests" not in p.relative_to(source).parts]
    )
    return {
        "revision": hashlib.sha256(index.read_bytes()).hexdigest(),
        "checkout": str(root),
        "built_at": datetime.fromtimestamp(built.st_mtime, UTC).isoformat(),
        "backend_changed": backend_inputs(root) != loaded_backend,
        "frontend_stale": any(stamp > built.st_mtime_ns for _, stamp, _ in inputs),
    }


class LabSettings(Settings):
    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        # Even inherited shell variables must never enable a live integration.
        return (init_settings,)


class LabClock(datetime):
    offset = timedelta()

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) + cls.offset


def signed(chat, token):
    values = {
        "auth_date": str(int(LabClock.now(UTC).timestamp())),
        "user": json.dumps({"id": chat}, separators=(",", ":")),
    }
    message = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    values["hash"] = hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def make_app(directory):
    loaded_backend = backend_inputs(ROOT)
    token = "123456:" + secrets.token_urlsafe(32)
    settings = LabSettings(
        database_url=f"sqlite:///{directory}/lab.db",
        test_telegram_token=token,
        synthetic=True,
        pilot=True,
        catalog_enabled=False,
        food_quota=1000,
    )
    factory = sessions(settings.database_url)
    Base.metadata.create_all(factory.kw["bind"])
    lock = threading.RLock()
    current = {
        "key": "",
        "chats": {},
        "scenario": "diary",
        "network": "normal",
        "recognition": "success",
        "platform": "ios",
    }
    original = miniapp.call
    miniapp.datetime = LabClock

    def simulated_call(factory, settings, body, raw):
        with lock:
            action = body.get("action")
            # Use real authentication, generation checks, drafts, receipts and
            # diary mutations; only the external recognition answer is simulated.
            if action == "recognize":
                if current["recognition"] == "error":
                    return 400, {"error": "Тестовая ошибка распознавания. Повторите попытку."}
                data = body.get("data", {})
                text = str(data.get("text", "")).strip()
                item = food(MAINS[0])
                if text:
                    item["name"] = text[:120]
                if data.get("id"):
                    body = {
                        **body,
                        "action": "draft_update",
                        "data": {"id": data["id"], "version": data["version"], "items": [item]},
                    }
                else:
                    body = {
                        **body,
                        "action": "new_food",
                        "data": {"day": data.get("day"), "items": [item]},
                    }
            status, result = original(factory, settings, body, raw)
            if status == 200 and action == "bootstrap":
                result["result"]["recognition"] = True
            return status, result

    miniapp.call = simulated_call
    app = miniapp.create_app(settings, factory, ASSETS)
    # The dashboard is the sole controller. No cross-origin requests can mutate
    # the fixture controls; frames use the real signed Mini App API.
    origin = f"http://127.0.0.1:{PORT}"

    @web.middleware
    async def conditions(request, handler):
        if request.path == "/api":
            network = current["network"]
            if network == "offline":
                return web.json_response({"error": "Тестовая сеть недоступна"}, status=503)
            if network == "error":
                return web.json_response({"error": "Тестовая ошибка сервера"}, status=500)
            if network == "slow":
                await asyncio.sleep(1.5)
            if current["recognition"] == "slow":
                try:
                    body = await request.json()
                    if body.get("action") == "recognize":
                        await asyncio.sleep(3)
                except (ValueError, AttributeError):
                    pass
        return await handler(request)

    app.middlewares.append(conditions)

    def controller(request):
        if request.host != f"127.0.0.1:{PORT}" or request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()

    async def reset(request):
        controller(request)
        body = await request.json()
        scenario = body.get("scenario", "diary")
        platform = body.get("platform", "ios")
        if scenario not in SCENARIOS or platform not in ("ios", "android"):
            raise web.HTTPBadRequest()
        try:
            zone = body.get("zone", "Europe/Moscow")
            ZoneInfo(zone)
            offset = int(body.get("offset", 0))
            if abs(offset) > 365 * 86400:
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            raise web.HTTPBadRequest()
        # New account identities on every reset; old pending requests cannot
        # change the newly seeded accounts.
        chats = {design: 100000000 + secrets.randbelow(900000000) for design in DESIGNS}
        key = secrets.token_urlsafe(24)

        def prepare():
            with lock:
                previous = settings.allowlist
                old_offset = LabClock.offset
                LabClock.offset = timedelta(seconds=offset)
                settings.allowlist = ",".join(map(str, chats.values()))
                try:
                    now = LabClock.now(UTC)
                    for chat in chats.values():
                        seed(factory, settings, chat, scenario, zone, now)
                except Exception:
                    settings.allowlist = previous
                    LabClock.offset = old_offset
                    raise
                current.update(
                    key=key,
                    chats=chats,
                    scenario=scenario,
                    platform=platform,
                    network="normal",
                    recognition="success",
                )

        await asyncio.to_thread(prepare)
        return web.json_response(
            {
                "frames": {
                    design: f"http://127.0.0.1:{PORT + i + 1}/frame?key={key}&renderer={design}"
                    for i, design in enumerate(DESIGNS)
                },
                "key": key,
            }
        )

    async def configure(request):
        controller(request)
        body = await request.json()
        network = body.get("network")
        recognition = body.get("recognition")
        if network not in NETWORKS or recognition not in RECOGNITION:
            raise web.HTTPBadRequest()
        current.update(network=network, recognition=recognition)
        return web.json_response({"ok": True})

    async def dashboard(request):
        if request.host != f"127.0.0.1:{PORT}":
            raise web.HTTPNotFound()
        return web.FileResponse(FILES / "index.html", headers={"Cache-Control": "no-store"})

    async def frame(request):
        design = request.query.get("renderer")
        if (
            not design
            or design not in DESIGNS
            or request.query.get("key") != current["key"]
            or design not in current["chats"]
            or request.host != f"127.0.0.1:{PORT + DESIGNS.index(design) + 1}"
        ):
            raise web.HTTPNotFound()
        config = {
            "key": current["key"],
            "design": design,
            "parent": origin,
            "initData": signed(current["chats"][design], token),
            "scenario": current["scenario"],
            "platform": current["platform"],
            "offset": int(LabClock.offset.total_seconds() * 1000),
        }
        html = (ASSETS / "index.html").read_text()
        # Keep the application bundle unchanged. Replace the external Telegram
        # script with an isolated, local emulation before the application mounts.
        telegram = '<script src="https://telegram.org/js/telegram-web-app.js"></script>'
        if telegram not in html:
            raise RuntimeError("Telegram bootstrap script was not found in the test build")
        # The same origin retains local storage on an ordinary reload, but a new
        # scenario clears all pending-operation markers and preferences.
        html = html.replace(
            telegram,
            "<script>window.__labConfig="
            + json.dumps(config)
            + ';</script><script src="/lab/bridge.js"></script>',
        )
        return web.Response(
            text=html,
            content_type="text/html",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    app.router.add_get("/lab", dashboard)

    async def revision(_request):
        return web.json_response(
            build_status(ROOT, ASSETS, loaded_backend), headers={"Cache-Control": "no-store"}
        )

    app.router.add_get("/lab/revision", revision)
    app.router.add_post("/lab/reset", reset)
    app.router.add_post("/lab/config", configure)
    app.router.add_get("/frame", frame)
    app.router.add_get("/lab/bridge.js", lambda _: web.FileResponse(FILES / "bridge.js"))
    app.router.add_get("/lab/dashboard.js", lambda _: web.FileResponse(FILES / "dashboard.js"))
    app.router.add_get("/lab/style.css", lambda _: web.FileResponse(FILES / "style.css"))
    return app


async def serve():
    if not (ASSETS / "index.html").is_file():
        raise RuntimeError("Build the test assets before launching the lab")
    with TemporaryDirectory(prefix="nutrium-lab-") as directory:
        runner = web.AppRunner(make_app(directory), access_log=None)
        await runner.setup()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            loop.add_signal_handler(sig, stop.set)
        try:
            for port in range(PORT, PORT + 5):
                await web.TCPSite(runner, "127.0.0.1", port).start()
            print(f"Nutrium Lab: http://127.0.0.1:{PORT}/lab", flush=True)
            await stop.wait()
        finally:
            await runner.cleanup()
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                loop.remove_signal_handler(sig)


if __name__ == "__main__":
    asyncio.run(serve())
