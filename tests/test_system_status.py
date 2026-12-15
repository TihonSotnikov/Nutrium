import datetime as datetime_module
import json
import runpy
from datetime import UTC, datetime, timedelta

from nutrium import system_status
from nutrium.application import Diary
from nutrium.config import Settings


def test_host_collector_supports_python_without_datetime_utc(monkeypatch, tmp_path):
    # The VPS runs the standalone collector with system Python 3.10.
    monkeypatch.delattr(datetime_module, "UTC", raising=False)
    collector = runpy.run_path("ops/status-snapshot.py")
    archive = tmp_path / "nutrium-20261215T000000Z.dump.age"
    archive.write_bytes(b"fixture")
    observed = collector["latest_backup"](tmp_path)
    assert datetime.fromisoformat(observed).utcoffset() == timedelta(0)


def test_host_snapshot_is_fresh_and_allowlisted(tmp_path, monkeypatch):
    path = tmp_path / "snapshot.json"
    monkeypatch.setattr(system_status, "SNAPSHOT", path)
    now = datetime.now(UTC)
    raw = {
        "observed_at": (now - timedelta(seconds=30)).isoformat(),
        "services": {"miniapp": "healthy", "worker": "unhealthy", "bot": "secret"},
        "memory": {"total": 100, "available": 20, "private": "ignored"},
        "disk": {"total": 100, "available": 120},
        "backup_at": (now - timedelta(hours=5)).isoformat(),
        "private": "ignored",
    }
    assert system_status.host_status(now) is None
    path.write_text(json.dumps(raw))
    observed = system_status.host_status(now)
    assert observed == {
        "observed_at": raw["observed_at"],
        "services": {
            "miniapp": "healthy",
            "worker": "unhealthy",
            "bot": "unknown",
            "database": "unknown",
        },
        "memory": {"total": 100, "available": 20},
        "disk": None,
        "backup_at": raw["backup_at"],
    }
    assert system_status.host_status(now + timedelta(minutes=3)) is None
    path.write_text("invalid")
    assert system_status.host_status(now) is None


def test_queue_status_distinguishes_ready_lag_and_expired_leases(factory):
    now = datetime.now(UTC)
    with factory.begin() as db:
        app = Diary.create(db, Settings(_env_file=None, synthetic=True), now)
        assert system_status.status(app)["oldest_expired_lease_seconds"] == 0
        app.job("mini_food", "waiting", {}, due=now - timedelta(seconds=70))
        app.job("mini_food", "active", {}, due=now + timedelta(seconds=90)).status = "running"
        app.job("report", "stuck", {}, due=now - timedelta(seconds=190)).status = "sending"
        app.job("mini_food", "done", {}, due=now - timedelta(days=1)).status = "done"
        db.flush()
        status = system_status.status(app)
        assert status["oldest_ready_seconds"] == 70
        assert status["oldest_expired_lease_seconds"] == 190
