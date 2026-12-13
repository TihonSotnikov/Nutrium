"""Fingerprint exactly the candidate source inputs, not Git status or secrets."""

import hashlib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = [
    root / name
    for name in (
        "Dockerfile",
        ".dockerignore",
        "compose.yaml",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "alembic.ini",
        "webapp/package.json",
        "webapp/package-lock.json",
        "webapp/index.html",
        "webapp/vite.config.ts",
        "webapp/tsconfig.json",
    )
]
for directory in ("nutrium", "migrations", "webapp/src"):
    files.extend(
        p
        for p in (root / directory).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".")
    )
digest = hashlib.sha256()
for path in sorted(files):
    digest.update(path.relative_to(root).as_posix().encode() + b"\0")
    digest.update(hashlib.sha256(path.read_bytes()).digest())
print(digest.hexdigest())
