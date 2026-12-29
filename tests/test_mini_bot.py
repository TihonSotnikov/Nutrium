from types import SimpleNamespace

import pytest

from nutrium.telegram import launch_markup, launch_url


@pytest.mark.parametrize(
    ("destination", "label"),
    [
        ("", "Открыть Nutrium"),
        ("report_example", "Посмотреть отчёт"),
        ("proposal_example", "Сравнить цели питания"),
        ("food", "Записать еду"),
        ("weight", "Открыть Nutrium"),
        ("survey", "Пройти опрос"),
    ],
)
def test_launch_button_describes_destination(destination, label, monkeypatch):
    monkeypatch.delenv("NUTRIUM_RELEASE", raising=False)
    settings = SimpleNamespace(miniapp_url="https://example.test/")
    button = launch_markup(settings, destination).inline_keyboard[0][0]
    assert button.text == label
    expected = "https://example.test"
    if destination:
        expected += "?destination=" + destination
    assert button.web_app.url == expected


def test_versioned_launch_preserves_destination(monkeypatch):
    release = "a" * 64
    monkeypatch.setenv("NUTRIUM_RELEASE", release)
    settings = SimpleNamespace(miniapp_url="https://example.test/")
    assert launch_url(settings) == f"https://example.test?release={release}"
    button = launch_markup(settings, "report_example").inline_keyboard[0][0]
    assert (
        button.web_app.url == f"https://example.test?release={release}&destination=report_example"
    )
