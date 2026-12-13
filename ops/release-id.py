"""Fingerprint exactly the candidate source inputs, not Git status or secrets."""

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
version_pattern = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
if sys.argv[1:] == ["--version"]:

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    tags = [
        tag
        for tag in git("tag", "--points-at", "HEAD").splitlines()
        if re.fullmatch("v" + version_pattern, tag)
    ]
    if len(tags) != 1 or git("status", "--porcelain"):
        sys.exit("Release version requires a clean checkout with exactly one product version tag")
    print(tags[0][1:])
    sys.exit(0)
if sys.argv[1:]:
    sys.exit("Usage: release-id.py [--version]")
version = os.environ.get("NUTRIUM_VERSION", "unversioned")
if version != "unversioned" and not re.fullmatch(version_pattern, version):
    sys.exit("Invalid NUTRIUM_VERSION")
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
digest.update(b"NUTRIUM_VERSION\0" + version.encode() + b"\0")
for path in sorted(files):
    digest.update(path.relative_to(root).as_posix().encode() + b"\0")
    digest.update(hashlib.sha256(path.read_bytes()).digest())
print(digest.hexdigest())
