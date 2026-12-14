import json
from datetime import UTC, datetime, timedelta

from nutrium import system_status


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
