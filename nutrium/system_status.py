"""Expose only fresh, allowlisted host observations to an authorized administrator."""

import json
import os
from datetime import datetime
from pathlib import Path

from nutrium.ops import oldest_expired_lease_seconds, oldest_ready_seconds

SNAPSHOT = Path("/run/nutrium-status/snapshot.json")
SERVICES = ("miniapp", "bot", "database", "worker")
STATES = ("healthy", "unhealthy", "starting", "stopped", "unknown")


def timestamp(value, now):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None and parsed <= now:
            return parsed
    except (ValueError, TypeError):
        pass
    return None


def resource(value):
    if isinstance(value, dict):
        total, available = value.get("total"), value.get("available")
        if type(total) is int and type(available) is int and 0 <= available <= total and total > 0:
            return {"total": total, "available": available}
    return None


def host_status(now):
    try:
        with SNAPSHOT.open() as file:
            raw = json.loads(file.read(8193))
        observed = timestamp(raw.get("observed_at"), now)
        if observed is None or (now - observed).total_seconds() > 180:
            return None
        services = raw.get("services", {})
        backup = timestamp(raw.get("backup_at"), now)
        return {
            "observed_at": observed.isoformat(),
            "services": {
                key: services.get(key) if services.get(key) in STATES else "unknown"
                for key in SERVICES
            },
            "memory": resource(raw.get("memory")),
            "disk": resource(raw.get("disk")),
            "backup_at": backup.isoformat() if backup else None,
        }
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def status(app):
    return {
        "checked_at": app.now.isoformat(),
        "version": os.environ.get("NUTRIUM_VERSION", "unversioned"),
        "oldest_ready_seconds": oldest_ready_seconds(app.db, app.now),
        "oldest_expired_lease_seconds": oldest_expired_lease_seconds(app.db, app.now),
        "host": host_status(app.now),
    }
