"""Round 04 regression contracts using only synthetic account data."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_miniapp_stage2 import FOOD, OWNER, SETTINGS, Client

from nutrium.application import uid
from nutrium.domain import Food
from nutrium.storage import Entry
from nutrium.telegram_identity import TelegramDiary


def test_report_immutable_paired_history_complete_zero_and_weight_comparison(factory):
    c = Client(factory)
    c.enroll()
    now = datetime.now(UTC)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, now)
        days = app.completed(14)

        def add(day, kind, data):
            db.add(
                Entry(
                    id=uid(),
                    owner=app.owner,
                    day=day.id,
                    config=day.config,
                    kind=kind,
                    confirmed=day.start + timedelta(hours=5),
                    data=data,
                )
            )

        def target(kcal):
            return {"kcal": kcal, "protein": 100, "fat": 80, "carbs": 250}

        def food(amount):
            return Food.model_validate({**FOOD, "amount": amount}).snapshot()

        for day, value in zip(days[:3], [77, 78, 79], strict=True):
            add(day, "weight", {"value": value})
        current = days[-7:]
        for day, status, goal in zip(
            current,
            ["complete", "complete", "complete", "incomplete", None, None, "incomplete"],
            [target(2000), target(2500), None, target(2200), target(2300), None, None],
            strict=True,
        ):
            day.status, day.historical_target = status, goal
        add(current[0], "food", food(250))
        add(current[2], "food", food(500))
        add(current[3], "food", food(750))
        add(current[4], "food", food(1000))
        for day, value in zip(current[:3], [75, 76, 74], strict=True):
            add(day, "weight", {"value": value})
        first_day = current[0].id
    preview = c.send("report_status", {"include_range": True})
    report = c.send("report", {"period": 7})
    assert preview == {
        "status": "available",
        "range": {"start": report["start"], "end": report["end"]},
    }
    nutrition = report["nutrition_summary"]
    assert nutrition["complete_count"] == 3
    assert nutrition["paired_count"] == 2
    assert nutrition["complete_average"] == pytest.approx(FOOD["basis"])
    assert nutrition["actual"] == pytest.approx({k: v / 2 for k, v in FOOD["basis"].items()})
    assert nutrition["target"] == {"kcal": 2250, "protein": 100, "fat": 80, "carbs": 250}
    assert [day["status"] for day in report["coverage"]] == [
        "complete",
        "complete",
        "complete",
        "incomplete",
        "unconfirmed",
        "missing",
        "incomplete",
    ]
    assert report["coverage"][1]["zero"] is True
    assert "zero" not in report["coverage"][5]
    assert report["weight_summary"] == {
        "count": 3,
        "average": 75,
        "change": -1,
        "previous_count": 3,
        "previous_average": 78,
        "average_change": -3,
    }
    assert len(report["weight_chart"]) == 7
    entry = next(e for e in c.send("diary", {"day": first_day})["entries"] if e["kind"] == "food")
    c.send(
        "entry_update",
        {"id": entry["id"], "version": entry["version"], "food": {**FOOD, "amount": 500}},
    )
    assert c.send("report_get", {"id": report["id"]}) == json.loads(json.dumps(report))
    assert c.send("report_status") == {"status": "duplicate"}
    assert (
        c.send("report", {"period": 14}, status=400)["error"]
        == "За эту дату уже сформирован отчёт."
    )
    assert len(c.send("reports")) == 1


def test_report_insufficient_facts_and_schedule_default_persists(factory):
    c = Client(factory)
    boot = c.enroll()
    assert boot["settings"]["weight"]["enabled"]
    assert boot["settings"]["weight"]["hour"] == 8
    assert c.send("report_status") == {"status": "insufficient"}
    assert (
        c.send("report", {"period": 7}, status=400)["error"]
        == "Данных пока недостаточно для отчёта."
    )
    assert c.send("reports") == []
    c.send("settings", {"schedule": ["weight", {"enabled": False, "hour": 8, "minute": 0}]})
    assert c.send("bootstrap")["settings"]["weight"]["enabled"] is False
    reopened = Client(factory)
    assert reopened.send("bootstrap")["settings"]["weight"]["enabled"] is False


def test_volume_basis_and_known_density_edit_original_once(factory):
    c = Client(factory)
    c.enroll()
    result = c.send("confirm_food", {"items": [FOOD]})
    entry = next(e for e in c.send("diary")["entries"] if e["id"] == result["ids"][0])
    volume = {**FOOD, "unit": "ml", "basis_unit": "ml", "density": None}
    edited = c.send("entry_edit", {"id": entry["id"], "version": entry["version"]})
    operation = uuid4().hex
    args = {"id": edited["id"], "version": edited["version"], "items": [volume]}
    assert c.send("confirm_food", args, op=operation) == c.send("confirm_food", args, op=operation)
    saved = next(e for e in c.send("diary")["entries"] if e["id"] == entry["id"])
    assert saved["data"]["actual"] == pytest.approx(FOOD["basis"])
    assert saved["data"]["basis_unit"] == "ml"
    assert saved["version"] == entry["version"] + 1
    for density, amount, unit, expected in [(None, 500, "ml", 640), (2, 500, "g", 320)]:
        c.send(
            "entry_update",
            {
                "id": saved["id"],
                "version": saved["version"],
                "food": {**volume, "density": density, "amount": amount, "unit": unit},
            },
        )
        foods = [e for e in c.send("diary")["entries"] if e["kind"] == "food"]
        assert len(foods) == 1
        saved = foods[0]
        assert saved["id"] == entry["id"]
        assert saved["data"]["actual"]["kcal"] == pytest.approx(expected)


def test_all_history_retains_old_explicit_zero_without_a_food_entry(factory):
    c = Client(factory)
    c.enroll()
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        day = app.day_at(app.now - timedelta(days=500))
        day.closed = True
        day.status = "complete"
        oldest = day.id
    history = c.send("history", {"period": 0, "minimum": 366})
    assert len(history) > 500
    assert history[0]["day"] == oldest
    assert history[0]["actual"]["kcal"] == 0
    assert history[0]["completeness"] == "complete"


def test_expired_access_preserves_export_and_deletion(factory, monkeypatch):
    monkeypatch.setattr(SETTINGS, "pilot", False)
    c = Client(factory)
    plan = {**c.enroll()["meal_plan"], "enabled": True}
    c.send("settings", {"meal_plan": plan})
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        app.account.trial_until = app.now - timedelta(days=1)
        app.account.paid_until = None
    boot = c.send("bootstrap")
    assert boot["access"] == "expired"
    assert not boot.get("diary")
    exported = c.send("export")
    assert exported["settings"]["meal_plan"] == plan
    c.send("abandon_food", status=400)
    c.send("delete_account", {"confirm": True})
    assert c.send("bootstrap")["access"] == "onboarding"
