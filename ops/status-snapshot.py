"""Collect a bounded, non-secret host snapshot for the read-only admin panel."""

import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SERVICES = ("miniapp", "bot", "database", "worker")
OUTPUT = Path("/var/lib/nutrium/status/snapshot.json")
UTC = timezone.utc  # noqa: UP017 - system Python 3.10


def service_status():
    try:
        result = subprocess.run(
            ["docker", "compose", "ps", "--all", "--format", "json"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        rows = (
            json.loads(result)
            if result.startswith("[")
            else [json.loads(line) for line in result.splitlines()]
        )
        statuses = {}
        for service in SERVICES:
            matches = [row for row in rows if row.get("Service") == service]
            if not matches:
                statuses[service] = "stopped"
            elif len(matches) != 1:
                statuses[service] = "unknown"
            else:
                row = matches[0]
                health = row.get("Health")
                statuses[service] = (
                    "stopped"
                    if row.get("State") != "running"
                    else health
                    if health in ("healthy", "unhealthy", "starting")
                    else "unknown"
                )
        return statuses
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return dict.fromkeys(SERVICES, "unknown")


def memory_status():
    try:
        values = {
            line.split(":")[0]: int(line.split()[1]) * 1024
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith(("MemTotal:", "MemAvailable:"))
        }
        return {"total": values["MemTotal"], "available": values["MemAvailable"]}
    except (OSError, ValueError, KeyError):
        return None


def disk_status(path):
    try:
        stat = os.statvfs(path)
        return {"total": stat.f_blocks * stat.f_frsize, "available": stat.f_bavail * stat.f_frsize}
    except OSError:
        return None


def latest_backup(directory):
    try:
        archives = [
            p.stat().st_mtime
            for p in directory.glob("nutrium-????????T??????Z.dump.age")
            if p.is_file() and not p.is_symlink() and p.stat().st_size > 0
        ]
        return datetime.fromtimestamp(max(archives), UTC).isoformat() if archives else None
    except OSError:
        return None


def main():
    backup_dir = Path(os.environ["NUTRIUM_BACKUP_DIR"])
    snapshot = {
        "observed_at": datetime.now(UTC).isoformat(),
        "services": service_status(),
        "memory": memory_status(),
        "disk": disk_status("/"),
        "backup_at": latest_backup(backup_dir),
    }
    # Root-owned directory, read-only bind mount; atomically replace one file.
    with tempfile.NamedTemporaryFile(mode="w", dir=OUTPUT.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(snapshot, file)
            file.flush()
            os.fchmod(file.fileno(), 0o644)
            os.replace(temp, OUTPUT)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
