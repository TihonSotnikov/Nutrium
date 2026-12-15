import os

from webapp.lab.server import backend_inputs, build_status


def test_lab_reports_checkout_and_stale_inputs(tmp_path):
    root = tmp_path / "checkout"
    assets = root / "webapp/dist-lab"
    paths = (
        "pyproject.toml",
        "uv.lock",
        "nutrium/miniapp.py",
        "webapp/lab/server.py",
        "webapp/package-lock.json",
        "webapp/package.json",
        "webapp/index.html",
        "webapp/vite.config.ts",
        "webapp/tsconfig.json",
        "webapp/src/App.svelte",
    )
    for name in paths:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("initial")
    assets.mkdir()
    index = assets / "index.html"
    index.write_text("built")
    # Explicit times make the test independent of filesystem timestamp resolution.
    for path in (
        root / "webapp/src",
        root / "webapp/src/App.svelte",
        *(root / name for name in paths),
    ):
        os.utime(path, (100, 100))
    os.utime(index, (200, 200))
    loaded = backend_inputs(root)
    before = build_status(root, assets, loaded)
    assert before["checkout"] == str(root)
    assert not before["frontend_stale"] and not before["backend_changed"]
    os.utime(root / "webapp/src/App.svelte", (300, 300))
    assert build_status(root, assets, loaded)["frontend_stale"]
    index.write_text("rebuilt")
    os.utime(index, (400, 400))
    rebuilt = build_status(root, assets, loaded)
    assert rebuilt["revision"] != before["revision"] and not rebuilt["frontend_stale"]
    os.utime(root / "nutrium/miniapp.py", (500, 500))
    assert build_status(root, assets, loaded)["backend_changed"]
    current = backend_inputs(root)
    os.utime(root / "webapp/package-lock.json", (600, 600))
    assert build_status(root, assets, current)["backend_changed"]
