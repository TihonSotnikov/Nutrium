"""Bounded, allowlisted feedback context; arbitrary client metadata is discarded."""

import re
from math import isfinite

DESIGNS = ("A", "B", "C", "D")
RENDERERS = (*DESIGNS, "neutral")
SCREENS = (
    "welcome",
    "onboarding",
    "diary",
    "capture",
    "review",
    "meal",
    "portion",
    "stats",
    "settings",
    "profile",
    "target",
    "report",
    "about",
    "privacy",
    "survey",
    "feedback",
    "error",
)
OVERLAYS = (
    "none",
    "capture",
    "recognition",
    "confirmation",
    "weight",
    "camera",
    "photo_source",
    "update",
    "target",
    "duplicate_meal",
)
SETTINGS_PAGES = ("", "notifications", "meals", "clock", "access", "admin")
PLATFORMS = (
    "ios",
    "android",
    "android_x",
    "macos",
    "tdesktop",
    "web",
    "weba",
    "webk",
    "unigram",
    "unknown",
)
EVENTS = (
    "open",
    "back",
    "network",
    "api_client",
    "api_server",
    "auth",
    "recognition",
    "media",
    "swipe_day",
    "swipe_back",
    "appearance",
)
RELEASE = re.compile(r"(?:[a-f0-9]{64}|local|unversioned)")
VERSION = re.compile(r"\d{1,3}(?:\.\d{1,3}){0,3}")
DEVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._+()-]{0,63}")


def mapping(value):
    return value if isinstance(value, dict) else {}


def member(value, allowed):
    return value if isinstance(value, str) and value in allowed else None


def number(value, maximum, *, decimal=False):
    if type(value) not in (int, float) or not 0 <= value <= maximum or not isfinite(value):
        return None
    if decimal:
        return round(value, 2)
    return int(value) if value == int(value) else None


def boolean(value):
    return value if type(value) is bool else None


def pattern(value, regex):
    return value if isinstance(value, str) and len(value) <= 64 and regex.fullmatch(value) else None


def present(values):
    return {key: value for key, value in values.items() if value is not None and value != {}}


def insets(value):
    value = mapping(value)
    return present(
        {key: number(value.get(key), 2000) for key in ("top", "bottom", "left", "right")}
    )


def sanitize_diagnostics(value):
    """Project onto a small typed schema, with no free text or arbitrary event metadata."""
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
        return None
    telegram = mapping(value.get("telegram"))
    geometry = mapping(value.get("geometry"))
    preferences = mapping(value.get("preferences"))
    events = []
    supplied = value.get("events")
    if isinstance(supplied, list):
        for event in supplied[-20:]:
            event = mapping(event)
            kind = member(event.get("kind"), EVENTS)
            screen = member(event.get("screen"), SCREENS)
            age = number(event.get("age_seconds"), 900)
            if kind is not None and screen is not None and age is not None:
                events.append({"kind": kind, "screen": screen, "age_seconds": age})
    return present(
        {
            "schema": 1,
            "release": pattern(value.get("release"), RELEASE),
            "design": member(value.get("design"), RENDERERS),
            "screen": member(value.get("screen"), SCREENS),
            "overlay": member(value.get("overlay"), OVERLAYS),
            "settings_page": member(value.get("settings_page"), SETTINGS_PAGES),
            "telegram": present(
                {
                    "platform": member(telegram.get("platform"), PLATFORMS),
                    "api_version": pattern(telegram.get("api_version"), VERSION),
                    "os": member(telegram.get("os"), ("iOS", "Android", "macOS")),
                    "client_version": pattern(telegram.get("client_version"), VERSION),
                    "device_model": pattern(telegram.get("device_model"), DEVICE),
                    "os_version": pattern(telegram.get("os_version"), VERSION),
                    "sdk_version": number(telegram.get("sdk_version"), 999),
                    "performance_class": member(
                        telegram.get("performance_class"), ("LOW", "AVERAGE", "HIGH")
                    ),
                    "fullscreen": boolean(telegram.get("fullscreen")),
                    "safe_area": insets(telegram.get("safe_area")),
                    "content_safe_area": insets(telegram.get("content_safe_area")),
                }
            ),
            "geometry": present(
                {
                    **{
                        key: number(geometry.get(key), 20000)
                        for key in (
                            "screen_width",
                            "screen_height",
                            "layout_width",
                            "layout_height",
                            "viewport_width",
                            "viewport_height",
                            "viewport_top",
                            "keyboard_inset",
                        )
                    },
                    "pixel_ratio": number(geometry.get("pixel_ratio"), 16, decimal=True),
                }
            ),
            "preferences": present(
                {
                    "reduced_motion": boolean(preferences.get("reduced_motion")),
                    "grouped_meals": boolean(preferences.get("grouped_meals")),
                }
            ),
            "events": events,
        }
    )
