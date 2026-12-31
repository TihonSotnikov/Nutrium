"""Stage 2 contracts through the production HTTP adapter and shared application."""

import asyncio
import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError

from nutrium.activity import ANCHORS, HOURS, classify
from nutrium.config import Settings
from nutrium.domain import DailyFact
from nutrium.miniapp import authenticate, call, create_app
from nutrium.storage import Entry, Record
from nutrium.telegram_identity import TelegramDiary

TOKEN = "123456:synthetic-fixture-token"
OWNER = 70123
OTHER = 70124
SETTINGS = Settings(
    _env_file=None,
    synthetic=True,
    test_telegram_token=TOKEN,
    allowlist=f"{OWNER},{OTHER}",
    admin_ids=str(OTHER),
    polza_key="",
    catalog_enabled=False,
)
PROFILE = {
    "birth": "2000-01-01",
    "sex": "male",
    "height": 180,
    "weight": 75,
    "goal": "maintain",
    "training": "none",
    "training_duration": "none",
    "everyday_routine": "seated_mobile",
    "zone": "Europe/Moscow",
}
FOOD = {
    "name": "Тестовое блюдо",
    "amount": 250,
    "unit": "g",
    "basis_amount": 250,
    "basis_unit": "g",
    "basis": {"kcal": 320, "protein": 12, "fat": 8, "carbs": 50},
}


def signed(user=OWNER, date=None):
    fields = {
        "auth_date": str(int((date or datetime.now(UTC)).timestamp())),
        "user": json.dumps({"id": user}, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    fields["hash"] = hmac.new(
        hmac.digest(b"WebAppData", TOKEN.encode(), "sha256"), check.encode(), hashlib.sha256
    ).hexdigest()
    return urlencode(fields)


class Client:
    def __init__(self, factory, user=OWNER):
        self.factory, self.raw, self.generation = factory, signed(user), None

    def send(self, action, data=None, *, op=None, status=200):
        if action == "profile_confirm":
            data = {"scope_version": 1, **(data or {})}
        code, result = call(
            self.factory,
            SETTINGS,
            {
                "action": action,
                "data": data or {},
                "operation": op or uuid4().hex,
                "generation": self.generation,
            },
            self.raw,
        )
        assert code == status, result
        if code == 200:
            self.generation = result["generation"]
            return result["result"]
        return result

    def enroll(self):
        self.send("bootstrap")
        draft = self.send("profile_preview", {"profile": PROFILE})
        assert draft["preview"]["target"]
        self.send(
            "profile_confirm", {"id": draft["id"], "version": draft["version"], "use_target": True}
        )
        return self.send("bootstrap")


@pytest.mark.parametrize(
    "error", [OperationalError("SELECT", {}, RuntimeError("private")), TimeoutError("private")]
)
def test_http_database_unavailability_is_retryable(factory, monkeypatch, caplog, error):
    import nutrium.miniapp as adapter

    async def exercise():
        async with TestClient(TestServer(create_app(SETTINGS, factory))) as client:

            async def post():
                return await client.post(
                    "/api",
                    json={"action": "bootstrap"},
                    headers={"X-Telegram-Init-Data": signed()},
                )

            def unavailable(*args):
                raise error

            with monkeypatch.context() as patch:
                patch.setattr(adapter, "call", unavailable)
                response = await post()
                assert response.status == 503
                assert response.headers["Cache-Control"] == "no-store"
                assert await response.json() == {
                    "error": "Сервер временно недоступен. Попробуйте позже."
                }
            response = await post()
            assert response.status == 200

    asyncio.run(exercise())
    assert "private" not in caplog.text


def test_telegram_signature_and_age():
    now = datetime.now(UTC)
    assert authenticate(signed(date=now), TOKEN, now) == OWNER
    with pytest.raises(ValueError):
        authenticate(signed(date=now - timedelta(hours=13)), TOKEN, now)
    with pytest.raises(ValueError):
        authenticate(signed().replace(str(OWNER), str(OTHER)), TOKEN, now)
    with pytest.raises(ValueError):
        authenticate(signed() + "&user=bad", TOKEN, now)


@pytest.mark.parametrize(
    "age,expected",
    [(20, ["iiila", "llaav", "aavvv", "vvvvv"]), (17, ["iiila", "lllav", "aaavv", "vvvvv"])],
)
def test_all_classifier_cells(age, expected):
    initials = {"inactive": "i", "low": "l", "active": "a", "very": "v"}
    for routine, row in zip(ANCHORS, expected, strict=True):
        assert (
            "".join(
                initials[
                    classify(routine, "none" if duration == "none" else "resistance", duration, age)
                ]
                for duration in HOURS
            )
            == row
        )


@pytest.mark.parametrize(
    "kcal,status,target,has_food,expected",
    [
        (349.99, None, 1000, True, False),
        (350, None, 1000, True, True),
        (0, "complete", 1000, False, True),
        (999, "incomplete", 1000, True, False),
        (1, None, None, True, True),
        (0, None, 1000, False, False),
    ],
)
def test_filter_boundary(kcal, status, target, has_food, expected):
    assert DailyFact(0, kcal, has_food, status, target, None, 1).eligible is expected


def test_end_to_end_and_retry(factory):
    c = Client(factory)
    initial = c.enroll()
    assert initial["diary"]["entries"][0]["data"]["value"] == 75
    draft = c.send("new_food", {"items": [FOOD]})
    operation = uuid4().hex
    first = c.send("confirm", {"id": draft["id"], "version": draft["version"]}, op=operation)
    assert (
        c.send("confirm", {"id": draft["id"], "version": draft["version"]}, op=operation) == first
    )
    saved = c.send("meal_save", {"food": FOOD})
    meal = c.send("meals")[0]
    assert saved["id"] == meal["id"]
    op = uuid4().hex
    args = {"id": meal["id"], "version": meal["version"], "amount": 125}
    for invalid in (0, -1, 100001, True, "125", None):
        c.send("meal_log", {**args, "amount": invalid}, status=400)
    c.send("meal_log", args, op=op)
    c.send("meal_log", args, op=op)
    diary = c.send("diary")
    foods = [e for e in diary["entries"] if e["kind"] == "food"]
    assert len(foods) == 2
    assert any(
        e["data"]["actual"] == {"kcal": 160, "protein": 6, "fat": 4, "carbs": 25} for e in foods
    )
    assert diary["total"]["kcal"] == 480
    after = c.send("meals")[0]
    assert after["food"] == meal["food"]
    assert after["version"] == meal["version"]
    assert after["uses"] == meal["uses"] + 1
    other = Client(factory, OTHER)
    other.enroll()
    other.send("entry_edit", {"id": foods[0]["id"], "version": foods[0]["version"]}, status=400)
    assert other.send("diary")["total"]["kcal"] == 0
    c.send("admin_feedback", status=400)
    c.send("event", {"screen": "diary", "action": "open", "food": "not allowed in diagnostics"})
    c.send("feedback", {"text": "Test feedback", "screen": "diary"})
    feedback = other.send("admin_feedback_detail", {"id": other.send("admin_feedback")[0]["id"]})[
        "data"
    ]
    assert feedback["context"] is None
    assert feedback["screen"] is None and feedback["design"] is None
    c.send("settings", {"weight_recording": False})
    assert c.send("bootstrap")["weight_recording"] is False
    c.send("weight", {"value": 76}, status=400)
    c.send("report", status=400)
    c.send("settings", {"weight_recording": True})
    replacement = c.send("weight", {"value": 76})["draft"]
    c.send("confirm", {"id": replacement["id"], "version": replacement["version"]})
    with factory() as db:
        assert len(db.scalars(select(Entry).where(Entry.kind == "food")).all()) == 2
        assert not db.scalars(select(Record).where(Record.kind == "quota")).all()
        assert not db.scalars(select(Record).where(Record.kind == "mini_diagnostic")).all()


def test_future_diary_uses_regular_entry_workflows(factory):
    c = Client(factory)
    today = c.enroll()["diary"]
    tomorrow = c.send("diary", {"day": today["next"]["id"]})
    later = c.send("diary", {"day": tomorrow["next"]["id"]})
    assert tomorrow["previous"]["id"] == today["id"]
    assert later["previous"]["id"] == tomorrow["id"]
    assert c.send("diary", {"day": later["date"]})["id"] == later["id"]
    assert c.send("diary", {"day": later["start"]})["id"] == later["id"]
    draft = c.send("new_food", {"items": [FOOD], "day": tomorrow["id"]})
    result = c.send("confirm", {"id": draft["id"], "version": draft["version"]})
    assert result["day"] == tomorrow["id"]
    entry = c.send("diary", {"day": tomorrow["id"]})["entries"][0]
    c.send(
        "entry_update",
        {"id": entry["id"], "version": entry["version"], "food": {**FOOD, "amount": 125}},
    )
    updated = c.send("diary", {"day": tomorrow["id"]})
    assert updated["total"]["kcal"] == 160
    entry = updated["entries"][0]
    move = c.send(
        "entry_move", {"id": entry["id"], "version": entry["version"], "day": later["id"]}
    )
    c.send("confirm", {"id": move["id"], "version": move["version"]})
    assert c.send("diary", {"day": tomorrow["id"]})["entries"] == []
    saved = c.send("meal_save", {"food": FOOD})
    meal = next(m for m in c.send("meals") if m["id"] == saved["id"])
    c.send("meal_log", {"id": meal["id"], "version": meal["version"], "day": later["id"]})
    c.send("weight", {"day": later["id"], "value": 76})
    assert c.send("diary", {"day": later["id"]})["total"]["kcal"] == 480
    assert c.send("diary")["total"]["kcal"] == 0
    assert c.send("history")[-1]["day"] == today["id"]
    assert c.send("history")[-1]["actual"]["weight"] == 75
    for entry in c.send("diary", {"day": later["id"]})["entries"]:
        removal = c.send("entry_delete", {"id": entry["id"], "version": entry["version"]})
        c.send("confirm", {"id": removal["id"], "version": removal["version"]})
    assert c.send("diary", {"day": later["id"]})["entries"] == []


def test_history_hourly_totals_and_untimed_entries(factory):
    c = Client(factory)
    today = c.enroll()["diary"]["id"]
    point = c.send("history")[-1]
    start = datetime.fromisoformat(point["start"])
    ids = []
    for _ in range(3):
        draft = c.send("new_food", {"items": [FOOD], "day": today})
        ids.append(c.send("confirm", {"id": draft["id"], "version": draft["version"]})["ids"][0])
    with factory() as db:
        for entry_id, offset in zip(ids, (4, 4.5, -1), strict=True):
            db.get(Entry, entry_id).confirmed = start + timedelta(hours=offset)
        db.commit()
    result = c.send("history", {"intraday": True})[-1]
    assert result["actual"]["kcal"] == 960
    assert result["intraday"]["hours"][4]["kcal"] == 640
    assert result["intraday"]["untimed"]["kcal"] == 320
    assert sum(values["kcal"] or 0 for values in result["intraday"]["hours"].values()) == 640
    assert "intraday" not in c.send("history")[-1]


def test_repeat_by_piece_scales_only_the_new_entry(factory):
    c = Client(factory)
    c.enroll()
    c.send("meal_save", {"food": {**FOOD, "item_count": 5}})
    meal = c.send("meals")[0]
    ref = {"id": meal["id"], "version": meal["version"]}
    for invalid in [True, 0, 1001, 2.5, "3"]:
        c.send("meal_log", {**ref, "item_count": invalid}, status=400)
    c.send("meal_log", {**ref, "item_count": 3, "amount": 55}, status=400)
    c.send("meal_log", {**ref, "item_count": 3})
    recent = c.send("recent_foods")[0]
    assert recent["food"]["item_count"] == 3
    assert recent["food"]["amount"] == 150
    assert c.send("meals")[0]["food"] == meal["food"]
    c.send("entry_repeat_now", {"id": recent["id"], "version": recent["version"], "item_count": 2})
    copies = c.send("recent_foods")
    assert copies[0]["food"]["amount"] == 100
    assert copies[0]["food"]["item_count"] == 2
    assert copies[1] == recent


def test_recent_foods_repeat_without_recognition(factory):
    c = Client(factory)
    b = c.enroll()
    today, tomorrow = b["diary"]["id"], b["diary"]["next"]["id"]
    assert c.send("recent_foods") == []
    quota = b["quota"]["remaining"]
    plan = b["meal_plan"]
    c.send("settings", {"meal_plan": {**plan, "enabled": True}})
    assert c.send("export")["settings"]["meal_plan"] == {**plan, "enabled": True}
    draft = c.send("new_food", {"items": [FOOD], "day": today})
    original_id = c.send("confirm", {"id": draft["id"], "version": draft["version"]})["ids"][0]
    original = c.send("recent_foods")[0]
    assert original["id"] == original_id
    data = {"id": original_id, "version": original["version"], "day": tomorrow, "meal_id": "lunch"}
    operation = uuid4().hex
    copy = c.send("entry_repeat_now", data, op=operation)
    assert c.send("entry_repeat_now", data, op=operation) == copy
    assert copy["ids"][0] != original_id
    entries = c.send("diary", {"day": tomorrow})["entries"]
    assert len(entries) == 1
    assert entries[0]["data"] == original["food"]
    assert entries[0]["meal_period"]["id"] == "lunch"
    review = c.send(
        "entry_repeat", {"id": original_id, "version": original["version"], "day": tomorrow}
    )
    assert review["items"][0]["amount"] == 250
    review = c.send("draft_update", {**refs(review)[0], "items": [{**FOOD, "amount": 125}]})
    c.send("food_review_save", {"groups": refs(review), "origin": tomorrow, "meal_id": "dinner"})
    assert c.send("diary", {"day": tomorrow})["total"]["kcal"] == 480
    assert c.send("diary", {"day": today})["total"]["kcal"] == 320
    assert c.send("bootstrap")["quota"]["remaining"] == quota
    other = Client(factory, OTHER)
    other.enroll()
    assert other.send("recent_foods") == []
    other.send("entry_repeat_now", data, status=400)
    c.send("entry_repeat_now", {**data, "version": 999}, status=400)
    for i in range(22):
        d = c.send("new_food", {"items": [{**FOOD, "name": f"Блюдо {i}"}], "day": today})
        c.send("confirm", {"id": d["id"], "version": d["version"]})
    recent = c.send("recent_foods")
    assert len(recent) == 20
    assert [r["food"]["name"] for r in recent] == [f"Блюдо {i}" for i in range(21, 1, -1)]
    with factory() as db:
        assert not db.scalars(select(Record).where(Record.kind == "quota")).all()


def test_saved_meals_rank_by_decayed_diary_frequency(factory):
    c = Client(factory)
    c.enroll()
    foods = {name: {**FOOD, "name": name} for name in ("Regular", "Recent", "Old", "Unused")}
    for food in foods.values():
        c.send("meal_save", {"food": food})
    aged = {}
    for name, count, age in (("Regular", 4, 7), ("Recent", 1, 0), ("Old", 8, 70)):
        for _ in range(count):
            draft = c.send("new_food", {"items": [foods[name]]})
            entry_id = c.send("confirm", {"id": draft["id"], "version": draft["version"]})["ids"][0]
            aged[entry_id] = age
    with factory() as db:
        for entry_id, age in aged.items():
            row = db.get(Entry, entry_id)
            row.confirmed -= timedelta(days=age)
        db.commit()
    names = lambda: [row["food"]["name"] for row in c.send("meals")]
    assert names() == ["Regular", "Recent", "Old", "Unused"]
    # Deleting records removes their contribution; a repeat counts without template use.
    recent = next(row for row in c.send("recent_foods") if row["food"]["name"] == "Recent")
    for _ in range(3):
        c.send("entry_repeat_now", {"id": recent["id"], "version": recent["version"]})
    assert names() == ["Recent", "Regular", "Old", "Unused"]
    for row in c.send("recent_foods"):
        if row["food"]["name"] == "Recent":
            draft = c.send("entry_delete", {"id": row["id"], "version": row["version"]})
            c.send("confirm", {"id": draft["id"], "version": draft["version"]})
    assert names() == ["Regular", "Old", "Recent", "Unused"]


def test_update_notice_only_for_existing_profiles_and_persistent_ack(factory):
    from nutrium.storage import Account

    c = Client(factory)
    assert not c.send("bootstrap")["show_update"]
    assert not c.enroll()["show_update"]
    with factory.begin() as db:
        account = db.scalars(select(Account)).one()
        settings = dict(account.settings)
        settings.pop("update_notice_seen")
        account.settings = settings
    assert c.send("bootstrap")["show_update"]
    assert c.send("bootstrap")["show_update"]
    c.send("update_seen")
    assert not c.send("bootstrap")["show_update"]
    assert not c.send("bootstrap")["show_meal_update"]
    with factory() as db:
        account = db.scalars(select(Account)).one()
        assert account.settings["update_notice_seen"] == "weekly-report"
        assert account.settings["meal_plan"] == settings["meal_plan"]


def test_survey_timing_and_clear_generation(factory):
    c = Client(factory)
    c.enroll()
    assert c.send("bootstrap")["survey"] is None
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        row = app.record("mini_test", "enrolled")
        assert row.data == {}
        row.created -= timedelta(days=7, seconds=1)
    from nutrium.weekly_survey import QUESTIONS, applicable, options_for, rows_for

    survey = c.send("bootstrap")["survey"]
    assert survey["offer"] and len(survey["questions"]) == 40
    answers = {
        "_version": 2,
        "_section": 0,
        "_android": False,
        "details": {},
        "previous_tracking": "never",
    }
    assert survey["revision"] == 0
    assert c.send("survey_save", {"answers": answers, "revision": 0})["revision"] == 1
    c.send("survey_defer")
    assert c.send("bootstrap")["survey"]["offer"]
    assert c.send("bootstrap")["survey"]["draft"] == answers
    c.send("survey_submit", {"answers": answers, "revision": 1}, status=400)
    c.send(
        "survey_save",
        {"answers": {**answers, "methods": ["none", "text"]}, "revision": 1},
        status=400,
    )
    # Complete a minimal applicable route, then retain a stale inactive branch
    # in the saved draft: it must not enter the final analytics payload.
    for q in QUESTIONS:
        if q["optional"] or not applicable(q, answers) or q["id"] in answers:
            continue
        options = options_for(q, answers)
        value = options[0]["id"] if options else None
        if q["id"] == "methods":
            value = "none"
        if q["id"] == "incidents":
            value = "none"
        if q["kind"] == "multi":
            value = [value]
        if q["kind"] == "rank":
            value = ["D", "A", "C", "B"]
        if q["kind"] == "matrix":
            value = {
                r["id"]: "unavailable" if q["id"] == "feature_awareness" else options[0]["id"]
                for r in rows_for(q, answers)
            }
        answers[q["id"]] = value
    answers["correction_frequency"] = "half"
    c.send(
        "survey_submit",
        {"answers": {**answers, "visual_preference": ["A", "B"]}, "revision": 1},
        status=400,
    )
    c.send(
        "survey_save",
        {"answers": {**answers, "visual_preference": ["A", "A"]}, "revision": 1},
        status=400,
    )
    c.send("survey_save", {"answers": {**answers, "visual_preference": ["B", "A"]}, "revision": 1})
    assert c.send("bootstrap")["survey"]["draft"]["visual_preference"] == ["B", "A"]
    operation = uuid4().hex
    assert (
        c.send("survey_submit", {"answers": answers, "revision": 1}, status=400)["error"]
        == "Опрос изменён в другом окне. Откройте его заново."
    )
    first = c.send("survey_submit", {"answers": answers, "revision": 2}, op=operation)
    assert c.send("survey_submit", {"answers": answers, "revision": 2}, op=operation) == first
    assert (
        c.send("survey_save", {"answers": answers, "revision": 2}, status=400)["error"]
        == "Опрос изменён в другом окне. Откройте его заново."
    )
    assert c.send("bootstrap")["survey"] is None
    with factory() as db:
        completed = db.scalars(select(Record).where(Record.kind == "mini_survey")).all()
        assert len(completed) == 1
        assert completed[0].data == {
            k: v for k, v in answers.items() if k != "correction_frequency"
        }
    c.send("feedback", {"text": "Synthetic feedback outside diary export", "diagnostics": None})
    c.send("meal_save", {"food": FOOD})
    meal = c.send("meals")[0]
    draft = c.send("new_food", {"items": [FOOD]})
    c.send("confirm", {"id": draft["id"], "version": draft["version"]})
    before = c.send("export")
    assert before["saved_meals"] and before["diary"] and before["profile"]
    assert "Synthetic feedback outside diary export" not in str(before)
    assert not {"feedback", "survey", "diagnostics", "mini_survey"} & before.keys()
    old = c.generation
    c.send("clear", {"confirm": True})
    assert c.generation != old
    c.generation = old
    c.send("diary", status=409)
    c.send("bootstrap")
    assert not c.send("diary")["entries"]
    after = c.send("export")
    assert after["profile"] == before["profile"]
    assert after["settings"] == before["settings"]
    assert after["saved_meals"] == before["saved_meals"]
    assert not after["reports"]
    assert all(entry["kind"] == "height" for day in after["diary"] for entry in day["entries"])
    assert c.send("meals")[0]["id"] == meal["id"]
    with factory() as db:
        assert (
            db.scalar(select(Record).where(Record.kind == "mini_survey")).data == completed[0].data
        )
        assert db.scalar(select(Record).where(Record.kind == "feedback")) is not None
    c.send("delete_account", {"confirm": True})
    with factory() as db:
        assert not db.scalars(
            select(Record).where(Record.kind.in_(("feedback", "mini_survey")))
        ).all()


def test_survey_rejects_stale_editor_and_preserves_receipt(factory):
    first, second = Client(factory), Client(factory)
    first.enroll()
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        app.record("mini_test", "enrolled").created -= timedelta(days=8)
        # A draft created before revisions were introduced remains readable.
        app.record(
            "mini_survey",
            "draft_v2",
            {"answers": {"_version": 2, "_section": 0, "_android": False, "details": {}}},
        )
    initial = first.send("bootstrap")["survey"]
    assert second.send("bootstrap")["survey"] == initial
    assert initial["revision"] == 0
    a = {**initial["draft"], "previous_tracking": "never"}
    b = {**initial["draft"], "previous_tracking": "regular"}
    operation = uuid4().hex
    assert first.send("survey_save", {"answers": a, "revision": 0}, op=operation)["revision"] == 1
    for data in ({"answers": b}, {"answers": b, "revision": False}, {"answers": b, "revision": 0}):
        assert (
            second.send("survey_save", data, status=400)["error"]
            == "Опрос изменён в другом окне. Откройте его заново."
        )
    current = second.send("bootstrap")["survey"]
    assert current["draft"] == a
    assert (
        second.send("survey_save", {"answers": b, "revision": current["revision"]})["revision"] == 2
    )
    assert first.send("survey_save", {"answers": a, "revision": 0}, op=operation)["revision"] == 1
    assert first.send("bootstrap")["survey"]["draft"] == b


def run_food_job(factory):
    """Run the fixture's single ready food job without swallowing provider assertions."""
    from nutrium import mini_recognition, worker
    from nutrium.storage import Job

    with factory() as db:
        owner, key = db.execute(
            select(Job.owner, Job.id).where(Job.kind == "mini_food", Job.status == "ready")
        ).one()
    kind, attempt = worker.claim(factory, SETTINGS, key, owner)
    assert kind == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key, attempt)
    return owner, key


def test_worker_recognition_preview_and_one_charge(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import MiniFoodRecognition

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    draft = c.send("recognize", {"text": "Тестовое блюдо"})
    assert draft["processing"]
    waiting = {"waiting_for": refs(draft)[0]}
    assert c.send("drafts", waiting) is None
    assert c.send("drafts")[0]["processing"]
    other = Client(factory, OTHER)
    other.enroll()
    assert other.send("drafts", waiting) == []
    assert c.send("diary")["total"]["kcal"] == 0

    def fake_provider(settings, category, payload, image=None):
        assert category == "mini_food"
        assert set(payload) == {
            "text",
            "previous",
            "pending_label",
            "source_text",
            "selected_candidate",
            "question",
        }
        assert not payload["source_text"] and not payload["previous"]
        return Outcome(
            MiniFoodRecognition.model_validate({"candidates": [{"kind": "food", "foods": [FOOD]}]}),
            {"result": "ok", "cost_rub": 0},
        )

    monkeypatch.setattr(mini_recognition, "polza", fake_provider)
    run_food_job(factory)
    reviewed = c.send("drafts", waiting)[0]
    assert not reviewed["processing"]
    assert reviewed["items"][0]["actual"]["kcal"] == 320
    assert c.send("diary")["total"]["kcal"] == 0
    args = {"id": reviewed["id"], "version": reviewed["version"], "items": reviewed["items"]}
    op = uuid4().hex
    assert c.send("confirm_food", args, op=op) == c.send("confirm_food", args, op=op)
    assert c.send("diary")["total"]["kcal"] == 320
    with factory() as db:
        rows = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(rows) == 1 and rows[0].data["state"] == "charged"


def test_profile_edits_preserve_pins_and_require_current_version(factory):
    c = Client(factory)
    b = c.enroll()
    value = b["diary"]["target"]["kcal"]
    target = c.send("target_preview", {"pins": {"kcal": value}})
    c.send("confirm", {"id": target["id"], "version": target["version"]})
    b = c.send("bootstrap")
    draft = c.send(
        "profile_preview",
        {
            "profile": {**b["profile"], "height": 181},
            "base": b["profile_version"],
        },
    )
    assert draft["preview"]["pins"] == {"kcal": value}
    assert draft["preview"]["target"]["kcal"] == value
    c.send(
        "profile_confirm",
        {
            "id": draft["id"],
            "version": draft["version"],
            "use_target": True,
        },
    )
    assert c.send("energy")["pins"] == {"kcal": value}
    c.send("profile_preview", {"profile": b["profile"], "base": b["profile_version"]}, status=400)


@pytest.mark.parametrize("age", [13, 14, 18, 19])
def test_initial_profile_requires_age_and_scope(factory, age):
    c = Client(factory)
    c.send("bootstrap")
    today = datetime.now(ZoneInfo(PROFILE["zone"])).date()
    birth = today.replace(month=1, day=1, year=today.year - age).isoformat()
    raw = {**PROFILE, "birth": birth}
    if age < 14:
        c.send("profile_preview", {"profile": raw}, status=400)
        blocked = c.send("bootstrap")
        assert not blocked["profile"] and blocked["access"] == "onboarding"
        c.send("diary", status=400)
        assert not c.send("export")["diary"]
        return
    draft = c.send("profile_preview", {"profile": raw})
    assert draft["preview"]["target"]
    payload = {**refs(draft)[0], "use_target": True}
    c.send("profile_confirm", {**payload, "scope_version": None}, status=400)
    assert not c.send("bootstrap")["profile"]
    c.send("profile_confirm", payload)
    b = c.send("bootstrap")
    assert not b["profile_review_required"]
    assert b["personal_available"] and b["can_weigh"]
    assert b["diary"]["total"] is not None
    assert not {"risk", "circumstance_answer", "personalization"} & b["profile"].keys()


@pytest.mark.parametrize(
    "legacy",
    [
        {"risk": "other"},
        {"circumstance_answer": "yes"},
        {"personalization": False},
        {"sex": None},
    ],
)
def test_legacy_profile_review_preserves_data(factory, legacy):
    from nutrium.storage import Job
    from nutrium.worker import eligible

    c = Client(factory)
    b = c.enroll()
    day = b["diary"]["id"]
    weight = b["diary"]["entries"][0]
    c.send("confirm_food", {"items": [FOOD], "day": day})
    c.send("meal_save", {"food": FOOD})
    c.send("settings", {"weight_recording": False})
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        report = app.job("report", "transition-report", {})
        report.status = "sending"
        reminder = app.job("reminder", "transition-reminder", {})
        ids = report.id, reminder.id
        app.account.profile = {**app.account.profile, **legacy}
    b = c.send("bootstrap")
    assert b["profile_review_required"] and not b["personal_available"]
    assert not b["can_weigh"]
    for action in ("diary", "history", "energy", "drafts"):
        c.send(action, status=400)
    c.send("export")
    with factory() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        for job_id in ids:
            job = db.get(Job, job_id)
            assert job.status == "canceled" and not eligible(app, job)
        assert db.get(Entry, weight["id"]).data["value"] == weight["data"]["value"]
    draft = c.send("profile_preview", {"profile": PROFILE, "base": b["profile_version"]})
    payload = {**refs(draft)[0], "use_target": True}
    for invalid_scope in (None, True, 2):
        c.send("profile_confirm", {**payload, "scope_version": invalid_scope}, status=400)
    c.send("profile_confirm", {**payload, "use_target": False}, status=400)
    assert c.send("bootstrap")["profile_review_required"]
    c.send("profile_confirm", payload)
    b = c.send("bootstrap")
    assert not b["profile_review_required"]
    assert not b["weight_recording"] and not b["can_weigh"]
    assert b["diary"]["total"]["kcal"] == 320
    assert any(e["id"] == weight["id"] for e in b["diary"]["entries"])
    assert len(c.send("meals")) == 1


def test_birth_correction_blocks_diary_without_deleting_it(factory):
    c = Client(factory)
    b = c.enroll()
    c.send("confirm_food", {"items": [FOOD], "day": b["diary"]["id"]})
    birth = f"{datetime.now(ZoneInfo(PROFILE['zone'])).year - 13}-01-01"
    c.send(
        "profile_preview",
        {"profile": {**PROFILE, "birth": birth}, "base": b["profile_version"]},
        status=400,
    )
    payload = {"birth": birth, "base": b["profile_version"]}
    c.send("profile_birth_correct", payload, status=400)
    c.send("profile_birth_correct", {**payload, "confirm": True})
    b = c.send("bootstrap")
    assert b["profile_review_required"] and b["profile"]["birth"] == birth
    c.send("diary", status=400)
    c.send("export")
    draft = c.send("profile_preview", {"profile": PROFILE, "base": b["profile_version"]})
    c.send("profile_confirm", {**refs(draft)[0], "use_target": True})
    assert c.send("diary")["total"]["kcal"] == 320


def test_profile_review_interrupts_pending_recognition_without_losing_draft(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium.storage import Job
    from nutrium.worker import claim

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    b = c.enroll()
    draft = c.send("recognize", {"text": "Тестовое блюдо"})
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food"))
        key, owner = job.id, job.owner
    assert claim(factory, SETTINGS, key, owner) == ("mini_food", 1)
    c.send(
        "profile_birth_correct",
        {
            "birth": f"{datetime.now(UTC).year - 12}-01-01",
            "base": b["profile_version"],
            "confirm": True,
        },
    )
    with factory() as db:
        assert db.get(Job, key).status == "failed"
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"
    b = c.send("bootstrap")
    preview = c.send("profile_preview", {"profile": PROFILE, "base": b["profile_version"]})
    c.send("profile_confirm", {**refs(preview)[0], "use_target": True})
    recovered = next(row for row in c.send("drafts") if row["id"] == draft["id"])
    assert not recovered["processing"] and recovered["error"]


def test_birthday_review_uses_age_specific_method(factory):
    from nutrium.mini_service import dispatch

    before = datetime(2026, 12, 13, 12, tzinfo=UTC)
    raw = {**PROFILE, "birth": "2007-12-14"}
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, before, create=True)
        draft = dispatch(app, "profile_preview", {"profile": raw})
        dispatch(app, "profile_confirm", {**refs(draft)[0], "use_target": True, "scope_version": 1})
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, before + timedelta(days=1))
        b = dispatch(app, "bootstrap", {})
        assert b["diary"]["target"] is None
        assert b["age_review"] == "adult"
        assert not b["profile_review_required"]
        draft = dispatch(app, "profile_preview", {"profile": raw, "base": b["profile_version"]})
        dispatch(app, "profile_confirm", {**refs(draft)[0], "use_target": True})
        assert dispatch(app, "bootstrap", {})["diary"]["target"]


@pytest.mark.parametrize("legacy_unmarked", [False, True])
def test_legacy_age_boundary_requires_review(factory, legacy_unmarked):
    from nutrium.mini_service import dispatch

    before = datetime(2026, 12, 13, 12, tzinfo=UTC)
    birth = (before.date() + timedelta(days=1)).replace(year=before.year - 14).isoformat()
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, before, create=True)
        draft = dispatch(app, "profile_preview", {"profile": PROFILE})
        dispatch(app, "profile_confirm", {**refs(draft)[0], "use_target": True, "scope_version": 1})
        if legacy_unmarked:
            app.account.profile = {**app.account.profile, "birth": birth}
            app.account.settings = {
                k: v for k, v in app.account.settings.items() if k != "mini_age_band"
            }
            assert dispatch(app, "bootstrap", {})["profile_review_required"]
            assert app.account.settings["mini_age_band"] == "under14"
        else:
            dispatch(
                app,
                "profile_birth_correct",
                {"birth": birth, "base": app.account.profile_version, "confirm": True},
            )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, before + timedelta(days=1))
        b = dispatch(app, "bootstrap", {})
        assert b["profile_review_required"] and "diary" not in b
        draft = dispatch(
            app,
            "profile_preview",
            {"profile": {**PROFILE, "birth": birth}, "base": b["profile_version"]},
        )
        dispatch(app, "profile_confirm", {**refs(draft)[0], "use_target": True, "scope_version": 1})
        b = dispatch(app, "bootstrap", {})
        assert not b["profile_review_required"] and b["diary"]["target"]


def test_legacy_profile_preview_reconciles_before_bootstrap(factory):
    c = Client(factory)
    b = c.enroll()
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        assert app.account.active_target
        app.account.profile = {**app.account.profile, "risk": "other"}
    draft = c.send("profile_preview", {"profile": PROFILE, "base": b["profile_version"]})
    with factory() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        assert app.profile_review_required and app.account.active_target is None
        assert not app.account.observation
    c.send("profile_confirm", {**refs(draft)[0], "use_target": True})
    assert c.send("bootstrap")["diary"]["target"]


def test_old_profile_preview_requires_recalculation(factory):
    from nutrium.storage import Draft

    c = Client(factory)
    c.send("bootstrap")
    c.send("questionnaire", {"profile": PROFILE, "step": 8})
    draft = c.send("profile_preview", {"profile": PROFILE})
    with factory.begin() as db:
        row = db.get(Draft, draft["id"])
        row.data = {k: v for k, v in row.data.items() if k != "policy"}
    c.send(
        "profile_confirm",
        {"id": draft["id"], "version": draft["version"], "use_target": True},
        status=400,
    )
    assert not c.send("bootstrap").get("drafts")
    fresh = c.send("profile_preview", {"profile": PROFILE})
    c.send("profile_confirm", {"id": fresh["id"], "version": fresh["version"], "use_target": True})
    assert not c.send("bootstrap")["profile_review_required"]


def test_weight_optout_preserves_reports_and_history(factory):
    c = Client(factory)
    b = c.enroll()
    weight = b["diary"]["entries"][0]
    c.send("weight", {"value": 75, "day": b["diary"]["previous"]["id"]})
    report = c.send("report", {"period": 7})
    c.send("settings", {"weight_recording": False})
    assert c.send("report_get", {"id": report["id"]}) == json.loads(json.dumps(report))
    assert c.send("reports")[0]["id"] == report["id"]
    assert c.send("diary")["entries"][0] == weight
    c.send("entry_delete", {"id": weight["id"], "version": weight["version"]}, status=400)
    c.send("report", status=400)
    other = Client(factory, OTHER)
    other.enroll()
    other.send("report_get", {"id": report["id"]}, status=400)


def test_release_report_uses_completed_diary_days_and_reuses_the_snapshot(factory):
    c = Client(factory)
    diary = c.enroll()["diary"]
    assert c.send("release_report") is None
    assert c.send("reports") == []
    assert c.send("report_get", {"id": "removed", "allow_missing": True}) is None
    assert c.send("report_get", {"id": "removed"}, status=400)
    past = diary["previous"]["id"]
    for _ in range(4):
        c.send("confirm_food", {"items": [FOOD], "day": past})
    c.send("confirm_food", {"items": [FOOD]})
    report = c.send("release_report")
    assert report["period"] == 7
    assert report["end"] == diary["previous"]["date"]
    assert report["recorded_total"]["kcal"] == 4 * FOOD["basis"]["kcal"]
    assert report["curiosity"] == {"kind": "frequent", "food": FOOD["name"], "count": 4}
    assert c.send("release_report") == json.loads(json.dumps(report))
    assert len(c.send("reports")) == 1


def test_receipt_rejects_changed_payload(factory):
    c = Client(factory)
    c.enroll()
    op = uuid4().hex
    c.send("confirm_food", {"items": [FOOD]}, op=op)
    c.send("confirm_food", {"items": [{**FOOD, "amount": 500}]}, op=op, status=400)
    assert c.send("diary")["total"]["kcal"] == 320


def test_food_batches_atomic_idempotent_and_independent_days(factory):
    c = Client(factory)
    b = c.enroll()
    day = b["diary"]["id"]
    previous = b["diary"]["previous"]["id"]
    a = c.send("new_food", {"items": [FOOD], "day": day})
    b = c.send("new_food", {"items": [FOOD], "day": day})
    historical = c.send("new_food", {"items": [FOOD], "day": previous})

    def group(draft):
        return {key: draft[key] for key in ("id", "version", "items")}

    args = {"day": day, "groups": [group(a), group(b)]}
    c.send("confirm_food_groups", {**args, "groups": [group(a), group(historical)]}, status=400)
    c.send(
        "confirm_food_groups",
        {**args, "groups": [group(a), {**group(b), "version": b["version"] + 1}]},
        status=400,
    )
    c.send(
        "confirm_food_groups",
        {**args, "groups": [group(a), {**group(b), "items": [{**FOOD, "amount": -1}]}]},
        status=400,
    )
    assert c.send("diary")["total"]["kcal"] == 0
    op = uuid4().hex
    result = c.send("confirm_food_groups", args, op=op)
    assert len(result["ids"]) == 2
    assert c.send("confirm_food_groups", args, op=op) == result
    assert c.send("diary")["total"]["kcal"] == 640
    assert [d["id"] for d in c.send("drafts")] == [historical["id"]]
    c.send("confirm_food_groups", {"day": previous, "groups": [group(historical)]})
    assert c.send("diary", {"day": previous})["total"]["kcal"] == 320
    assert not c.send("drafts")


def test_partial_recognition_preserves_unresolved_and_workflow(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import MiniFoodRecognition

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    c.send("recognize", {"text": "Тестовое блюдо и ещё продукт"})
    responses = iter(
        [
            MiniFoodRecognition.model_validate(
                {
                    "candidates": [
                        {"kind": "food", "foods": [FOOD]},
                        {"kind": "clarify", "clarification": "portion"},
                    ]
                }
            ),
            None,
            MiniFoodRecognition.model_validate({"candidates": [{"kind": "food", "foods": [FOOD]}]}),
        ]
    )
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *args, **kwargs: Outcome(next(responses), {"result": "ok", "cost_rub": 0}),
    )

    run_food_job(factory)
    drafts = c.send("drafts")
    assert len(drafts) == 2
    ready = next(d for d in drafts if d["items"])
    unresolved = next(d for d in drafts if d["question"])
    c.send(
        "confirm_food_groups",
        {
            "day": ready["day"],
            "groups": [{k: d[k] for k in ("id", "version", "items")} for d in drafts],
        },
        status=400,
    )
    c.send(
        "confirm_food_groups",
        {"day": ready["day"], "groups": [{k: ready[k] for k in ("id", "version", "items")}]},
    )
    assert c.send("diary")["total"]["kcal"] == 320
    assert c.send("drafts")[0]["id"] == unresolved["id"]
    c.send("recognize", {"id": unresolved["id"], "version": unresolved["version"], "text": "100 г"})
    run_food_job(factory)
    failed = c.send("drafts")[0]
    assert failed["retry_available"] and failed["question"]
    c.send("recognize", {"id": failed["id"], "version": failed["version"], "retry": True})
    run_food_job(factory)
    reviewed = c.send("drafts")[0]
    c.send("confirm_food", {k: reviewed[k] for k in ("id", "version", "items")})
    assert c.send("diary")["total"]["kcal"] == 640
    with factory() as db:
        rows = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(rows) == 1 and rows[0].data["state"] == "charged"


def test_combined_capture_normalization_failure_retry_and_cancel(factory, monkeypatch):
    import base64
    import io
    import shutil
    import subprocess

    from PIL import Image
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import MiniFoodRecognition
    from nutrium.storage import Draft

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe are needed for actual audio normalization")
    photo = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "synthetic metadata"
    Image.new("RGB", (200, 300), "orange").save(photo, format="JPEG", exif=exif)
    audio = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
            "-c:a",
            "libopus",
            "-f",
            "ogg",
            "-",
        ],
        timeout=10,
    )
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    data = {
        "text": "Тестовое блюдо",
        "photos": [base64.b64encode(photo.getvalue()).decode()],
        "audio": base64.b64encode(audio).decode(),
    }
    draft = c.send("recognize", data)
    assert draft["processing"]
    assert not {"media", "audio", "input_text"}.intersection(draft)
    assert c.send("diary")["total"]["kcal"] == 0
    with factory() as db:
        row = db.get(Draft, draft["id"])
        normalized = base64.b64decode(row.data["media"][0]["image"])
        with Image.open(io.BytesIO(normalized)) as image:
            assert not image.getexif()
        assert base64.b64decode(row.data["audio"]).startswith(b"OggS")

    voice_responses = iter([None, "Сто граммов"])
    monkeypatch.setattr(
        mini_recognition,
        "transcribe",
        lambda settings, raw: Outcome(next(voice_responses), {"result": "ok", "cost_rub": 0}),
    )

    def recognize(settings, category, payload, image=None):
        assert category == "mini_food"
        assert "Сто граммов" in payload["text"]
        assert "Тестовое блюдо" in payload["text"]
        assert len(image) == 1
        return Outcome(
            MiniFoodRecognition.model_validate({"candidates": [{"kind": "food", "foods": [FOOD]}]}),
            {"result": "ok", "cost_rub": 0},
        )

    monkeypatch.setattr(mini_recognition, "polza", recognize)

    run_food_job(factory)
    failed = c.send("drafts")[0]
    assert failed["retry_available"] and failed["error"]
    with factory() as db:
        assert db.get(Draft, failed["id"]).data["media"]
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"
    c.send("recognize", {"id": failed["id"], "version": failed["version"], "retry": True})
    run_food_job(factory)
    reviewed = c.send("drafts")[0]
    assert reviewed["items"][0]["actual"]["kcal"] == 320
    assert c.send("diary")["total"]["kcal"] == 0
    c.send("draft_cancel", {"id": reviewed["id"], "version": reviewed["version"]})
    assert not c.send("drafts")
    with factory() as db:
        assert not db.get(Draft, reviewed["id"]).data
        rows = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(rows) == 1 and rows[0].data["state"] == "released"


def test_mini_cancel_during_provider_call_does_not_resurrect(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import MiniFoodRecognition
    from nutrium.storage import Draft

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    draft = c.send("recognize", {"text": "Тестовое блюдо"})

    def late_provider(*args, **kwargs):
        # The provider call must not hold the account lock.
        c.send("draft_cancel", {"id": draft["id"], "version": draft["version"]})
        return Outcome(
            MiniFoodRecognition.model_validate({"candidates": [{"kind": "food", "foods": [FOOD]}]}),
            {"result": "ok", "cost_rub": 0},
        )

    monkeypatch.setattr(mini_recognition, "polza", late_provider)
    run_food_job(factory)
    assert not c.send("drafts")
    assert c.send("diary")["total"]["kcal"] == 0
    with factory() as db:
        assert db.get(Draft, draft["id"]).state == "canceled"
        assert not db.get(Draft, draft["id"]).data
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"


def test_late_recognition_failure_leaves_the_new_worker_in_charge(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition, worker
    from nutrium.storage import Job

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    c.send("recognize", {"text": "Тестовое блюдо"})
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food"))
        owner, key = job.owner, job.id

    def late_failure(*args, **kwargs):
        # A second consumer takes over at lease expiry while the first is in flight.
        with factory() as db:
            due = db.get(Job, key).due
        monkeypatch.setattr(worker, "now", lambda: due)
        worker.claim(factory, SETTINGS, key, owner)
        raise RuntimeError("Late provider failure")

    monkeypatch.setattr(mini_recognition, "polza", late_failure)
    asyncio.run(worker.run_job(factory, SETTINGS, None, key, owner))
    # A delayed start with the expired claim must also leave attempt 2 untouched.
    mini_recognition.run(factory, SETTINGS, owner, key, 1)
    with factory() as db:
        job = db.get(Job, key)
        assert job.attempts == 2
        assert job.status == "running"
        assert job.due == worker.now() + worker.LEASE
    assert c.send("drafts")[0]["processing"]
    worker.crash_job(factory, SETTINGS, owner, key, 2)
    with factory() as db:
        job = db.get(Job, key)
        assert job.status == "ready" and job.due == worker.now() + timedelta(seconds=4)


def test_abandoned_mini_draft_expiry_clears_input(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium.scheduling import sweep
    from nutrium.storage import Draft, ModelCost

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    draft = c.send("recognize", {"text": "Тестовый незавершенный ввод"})
    with factory.begin() as db:
        row = db.get(Draft, draft["id"])
        row.updated -= timedelta(hours=24, seconds=1)
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        for key, days in (("expired", 31), ("retained", 29)):
            app.record("feedback", key, {"text": key}).created -= timedelta(days=days)
        for days in (89, 91):
            db.add(
                ModelCost(
                    owner=app.owner,
                    task=uuid4().hex,
                    attempt=1,
                    created=app.now - timedelta(days=days),
                    data={"provider": "polza", "cost_rub": 1},
                )
            )
    # Expiry must work without the owner reopening the Mini App.
    sweep(factory, SETTINGS, datetime.now(UTC))
    with factory() as db:
        row = db.get(Draft, draft["id"])
        assert row is None or (row.state == "canceled" and not row.data)
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"
        assert [r.key for r in db.scalars(select(Record).where(Record.kind == "feedback"))] == [
            "retained"
        ]
        assert len(list(db.scalars(select(ModelCost)))) == 1
    assert not c.send("drafts")
    assert c.send("diary")["total"]["kcal"] == 0


def refs(*drafts):
    return [{"id": d["id"], "version": d["version"]} for d in drafts]


def test_atomic_review_receipt_conflict_and_reopen(factory):
    c = Client(factory)
    boot = c.enroll()
    today, yesterday = boot["diary"]["id"], boot["diary"]["previous"]["id"]
    a = c.send("new_food", {"items": [FOOD], "day": today})
    b = c.send("new_food", {"items": [FOOD], "day": yesterday})
    updated = c.send("draft_update", {**refs(b)[0], "items": [{**FOOD, "amount": 125}]})
    c.send("abandon_food", {"groups": refs(a, b)}, status=400)
    assert {d["id"]: d["version"] for d in c.send("drafts")} == {
        a["id"]: a["version"],
        updated["id"]: updated["version"],
    }
    c.send("food_review_save", {"groups": refs(a, b), "origin": today}, status=400)
    assert c.send("diary", {"day": today})["total"]["kcal"] == 0
    assert c.send("diary", {"day": yesterday})["total"]["kcal"] == 0
    payload = {"groups": refs(a, updated), "origin": today}
    op = uuid4().hex
    saved = c.send("food_review_save", payload, op=op)
    reopened = Client(factory)
    assert not reopened.send("bootstrap").get("drafts")
    assert reopened.send("food_review_save", payload, op=op) == saved
    assert c.send("diary", {"day": today})["total"]["kcal"] == 320
    assert c.send("diary", {"day": yesterday})["total"]["kcal"] == 160
    assert not c.send("drafts")


def test_manual_partial_invalid_and_combine(factory):
    c = Client(factory)
    boot = c.enroll()
    day = boot["diary"]["id"]
    a, b, missing = c.send(
        "manual_prepare",
        {
            "day": day,
            "items": [
                FOOD,
                {**FOOD, "name": "Другое"},
                {**FOOD, "amount": None, "name": "Без порции"},
            ],
        },
    )
    assert missing["manual_input"]["amount"] is None
    assert not missing["items"]
    c.send("food_review_save", {"groups": refs(a, missing)}, status=400)
    combined = c.send("draft_combine", {"groups": refs(a, b)})
    assert combined["id"] == a["id"] and combined["items"][0]["actual"]["kcal"] == 640
    assert combined["items"][0]["amount"] == 500
    c.send("food_review_save", {"groups": refs(combined)})
    reopened = c
    draft = reopened.send("drafts")[0]
    assert draft["id"] == missing["id"] and draft["manual_input"]["amount"] is None
    fixed = reopened.send("draft_update", {**refs(draft)[0], "items": [FOOD]})
    assert fixed["manual_input"] is None
    reopened.send("confirm_food", {**refs(fixed)[0], "items": fixed["items"]})
    assert reopened.send("diary")["total"]["kcal"] == 960


def test_missing_nutrition_is_not_zero(factory):
    c = Client(factory)
    b = c.enroll()
    unknown = {**FOOD, "basis": {}}
    draft = c.send("manual_prepare", {"day": b["diary"]["id"], "items": [unknown]})[0]
    assert not draft["items"]
    assert all(value is None for value in draft["manual_input"]["basis"].values())
    c.send("food_review_save", {"groups": refs(draft)}, status=400)
    c.send("confirm_food", {"items": [unknown]}, status=400)
    zero = {**FOOD, "name": "Вода", "basis": {"kcal": 0, "protein": 0, "fat": 0, "carbs": 0}}
    fixed = c.send("draft_update", {**refs(draft)[0], "items": [zero]})
    c.send("food_review_save", {"groups": refs(fixed)})
    entries = [e for e in c.send("diary")["entries"] if e["kind"] == "food"]
    assert len(entries) == 1
    assert entries[0]["data"]["actual"]["kcal"] == 0


def test_receipt_reconciliation_prevents_delayed_repeat(factory):
    c = Client(factory)
    c.enroll()
    meal = c.send("meal_save", {"food": FOOD})
    data = {"id": meal["id"], "version": 1}
    missing_op = uuid4().hex
    assert c.send("receipt_resolve", {"id": missing_op}) == {"committed": False}
    c.send("meal_log", data, op=missing_op, status=400)
    op = uuid4().hex
    first = c.send("meal_log", data, op=op)
    assert c.send("receipt_resolve", {"id": op}) == {"committed": True}
    assert c.send("meal_log", data, op=op) == first
    assert c.send("diary")["total"]["kcal"] == 320
    c.send("meal_log", data)
    assert c.send("diary")["total"]["kcal"] == 640


def test_partial_provider_schema_and_selected_correction(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import parse_mini_food

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    source = "Овсянка, яблоко и неизвестный продукт"
    c.send("recognize", {"text": source})
    responses = iter(
        [
            {
                "candidates": [
                    {
                        "kind": "food",
                        "foods": [{**FOOD, "name": "Овсянка"}, {**FOOD, "name": "Яблоко"}],
                    },
                    {
                        "kind": "food",
                        "candidate_name": "Неизвестный продукт",
                        "foods": [{**FOOD, "amount": None}],
                    },
                ]
            },
            {"candidates": [{"kind": "food", "foods": [{**FOOD, "name": "Овсянка"}, FOOD]}]},
            {
                "candidates": [
                    {"kind": "food", "foods": [{**FOOD, "name": "Овсянка", "amount": 125}]}
                ]
            },
            {"candidates": [{"kind": "food", "foods": [{**FOOD, "name": "Уточнённый продукт"}]}]},
        ]
    )
    sent = []

    def provider(settings, category, payload, image=None):
        sent.append(payload)
        return Outcome(parse_mini_food(next(responses)), {"result": "ok", "cost_rub": 0})

    monkeypatch.setattr(mini_recognition, "polza", provider)

    run_food_job(factory)
    drafts = c.send("drafts")
    assert len(drafts) == 3
    a = next(d for d in drafts if d.get("candidate_hint") == "Овсянка")
    b = next(d for d in drafts if d.get("candidate_hint") == "Яблоко")
    unresolved = next(d for d in drafts if d.get("question"))
    assert unresolved["candidate_hint"] == "Неизвестный продукт"
    c.send("recognize", {**refs(a)[0], "text": "Исправь порцию"})
    c.send("recognize", {**refs(b)[0], "text": "Параллельное уточнение"}, status=400)
    run_food_job(factory)
    failed = next(d for d in c.send("drafts") if d["id"] == a["id"])
    assert failed["error"] and failed["items"] == a["items"]
    assert sent[-1]["source_text"] == source and sent[-1]["selected_candidate"] == "Овсянка"
    c.send("recognize", {**refs(failed)[0], "retry": True})
    run_food_job(factory)
    fixed = next(d for d in c.send("drafts") if d["id"] == a["id"])
    assert fixed["items"][0]["actual"]["kcal"] == 160
    assert next(d for d in c.send("drafts") if d["id"] == b["id"]) == b
    c.send("food_review_save", {"groups": refs(fixed, b)})
    assert c.send("diary")["total"]["kcal"] == 480
    c.send("recognize", {**refs(unresolved)[0], "text": "Уточнение"})
    run_food_job(factory)
    assert sent[-1]["selected_candidate"] == unresolved["candidate_hint"]
    final = c.send("drafts")[0]
    c.send("confirm_food", {**refs(final)[0], "items": final["items"]})
    with factory() as db:
        quota = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(quota) == 1 and quota[0].data["state"] == "charged"
        assert not db.scalar(select(Record).where(Record.kind == "mini_source"))


def test_conflicting_label_preserves_known_basis_and_other_candidate(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import MiniFoodRecognition

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    label = {
        "name": "Творог",
        "basis_amount": 100,
        "basis_unit": "g",
        "energy": 120,
        "protein": 15,
        "fat": 5,
        "carbs": 4,
    }
    outputs = iter(
        [
            {"candidates": [{"kind": "food", "foods": [FOOD]}, {"kind": "label", "label": label}]},
            {
                "candidates": [
                    {"kind": "label", "label": {**label, "energy": 280, "consumed_amount": 150}}
                ]
            },
            {
                "candidates": [
                    {
                        "kind": "label",
                        "label": {**label, "energy": None, "protein": None, "consumed_amount": 150},
                    }
                ]
            },
        ]
    )
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(
            MiniFoodRecognition.model_validate(next(outputs)), {"result": "ok", "cost_rub": 0}
        ),
    )

    c.send("recognize", {"text": "Творог и другое блюдо"})
    run_food_job(factory)
    drafts = c.send("drafts")
    pending = next(d for d in drafts if d.get("pending"))
    ready = next(d for d in drafts if d["items"])
    c.send("recognize", {**refs(pending)[0], "text": "150 г"})
    run_food_job(factory)
    failed = next(d for d in c.send("drafts") if d["id"] == pending["id"])
    assert failed["error"] and failed["pending"] == pending["pending"]
    assert next(d for d in c.send("drafts") if d["id"] == ready["id"]) == ready
    c.send("recognize", {**refs(failed)[0], "retry": True})
    run_food_job(factory)
    corrected = next(d for d in c.send("drafts") if d["id"] == pending["id"])
    assert corrected["items"][0]["actual"] == {"kcal": 180, "protein": 22.5, "fat": 7.5, "carbs": 6}
    assert corrected["label_source"]["nutrition"]["kcal"] == 120
    assert not corrected.get("pending")
    c.send("draft_cancel", refs(corrected)[0])
    c.send("draft_cancel", refs(ready)[0])
    with factory() as db:
        assert not db.scalar(select(Record).where(Record.kind == "mini_source"))
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"


def test_meal_offer_decline_delete_reoffer_and_history(factory):
    c = Client(factory)
    c.enroll()
    for _ in range(3):
        c.send("confirm_food", {"items": [FOOD]})
    assert not c.send("offers")
    c.send("confirm_food", {"items": [FOOD]})
    first = c.send("offers")[0]
    c.send("offer_answer", {"id": first["id"], "accept": False})
    for _ in range(9):
        c.send("confirm_food", {"items": [FOOD]})
    assert not c.send("offers")
    c.send("confirm_food", {"items": [FOOD]})
    c.send("offer_answer", {"id": c.send("offers")[0]["id"], "accept": True})
    meal = c.send("meals")[0]
    assert c.send("meal_save", {"food": FOOD})["existing"]
    changed = {**FOOD, "amount": 125}
    assert c.send("meal_save", {"food": changed})["duplicate"]["id"] == meal["id"]
    c.send("meal_save", {"food": changed, "id": meal["id"], "version": meal["version"]})
    c.send("meal_log", {"id": meal["id"], "version": meal["version"]}, status=400)
    current = c.send("meals")[0]
    c.send("meal_log", {"id": current["id"], "version": current["version"]})
    assert c.send("diary")["total"]["kcal"] == 14 * 320 + 160
    c.send("meal_delete", {"id": current["id"], "version": current["version"]})
    for _ in range(9):
        c.send("confirm_food", {"items": [FOOD]})
    assert not c.send("offers")
    c.send("confirm_food", {"items": [FOOD]})
    assert len(c.send("offers")) == 1
    assert c.send("diary")["total"]["kcal"] == 24 * 320 + 160
    with factory() as db:
        assert not db.scalar(select(Record).where(Record.kind == "quota"))


def test_round_one_target_confirmation_and_profile_edit(factory):
    c = Client(factory)
    c.send("bootstrap")
    draft = c.send("profile_preview", {"profile": PROFILE})
    payload = {"id": draft["id"], "version": draft["version"], "use_target": False}
    c.send("profile_confirm", payload, status=400)
    assert c.send("bootstrap")["profile"] is None
    c.send("profile_confirm", {**payload, "use_target": True})
    b = c.send("bootstrap")
    kcal = b["diary"]["target"]["kcal"]
    pin = c.send("target_preview", {"pins": {"kcal": kcal}})
    c.send("confirm", {"id": pin["id"], "version": pin["version"]})
    before = c.send("bootstrap")
    draft = c.send(
        "profile_preview",
        {
            "profile": {**before["profile"], "height": 181},
            "base": before["profile_version"],
        },
    )
    c.send("profile_confirm", {"id": draft["id"], "version": draft["version"], "use_target": False})
    after = c.send("bootstrap")
    assert after["profile"]["height"] == 181
    assert after["diary"]["target"] == before["diary"]["target"]
    assert c.send("energy")["pins"] == {"kcal": kcal}


def test_round_one_notification_settings_are_atomic(factory):
    c = Client(factory)
    c.enroll()
    before = c.send("bootstrap")["settings"]
    weight = {"enabled": True, "weekdays": [0, 2, 4], "hour": 9, "minute": 15}
    report = {"period": 14, "weekday": 3, "hour": 20, "minute": 30}
    c.send(
        "settings",
        {
            "weight_gap": False,
            "schedules": [
                ["weight", weight],
                ["report", {**report, "hour": 26}],
            ],
        },
        status=400,
    )
    assert c.send("bootstrap")["settings"] == before
    c.send("settings", {"weight_gap": False, "schedules": [["weight", weight], ["report", report]]})
    settings = c.send("bootstrap")["settings"]
    assert settings["weight_gap"] is False
    assert all(settings["weight"][k] == v for k, v in weight.items())
    assert all(settings["report"][k] == v for k, v in report.items())
    c.send("settings", {"weight_gap": True, "schedules": [["weight", weight], ["report", report]]})
    after = c.send("bootstrap")["settings"]
    assert after["weight"] == settings["weight"]
    assert after["report"] == settings["report"]


def test_round_one_voice_transcript_is_editable_before_recognition(factory, monkeypatch):
    from pydantic import SecretStr

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.storage import Job
    from nutrium.worker import claim

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    monkeypatch.setattr(mini_recognition, "normalize_audio", lambda raw: raw)
    monkeypatch.setattr(
        mini_recognition,
        "transcribe",
        lambda settings, raw: Outcome("Сто граммов", {"result": "ok", "cost_rub": 0}),
    )
    c = Client(factory)
    c.enroll()
    initial = c.send("bootstrap")["quota"]["remaining"]
    job = c.send("voice_start", {"audio": "T2dnUw=="})
    assert c.send("voice_status", job) == {"status": "processing"}
    with factory() as db:
        owner = db.get(Job, job["id"]).owner
    kind, attempt = claim(factory, SETTINGS, job["id"], owner)
    assert kind == "mini_voice"
    mini_recognition.run_voice(factory, SETTINGS, owner, job["id"], attempt)
    assert c.send("voice_status", job) == {"status": "done", "text": "Сто граммов"}
    assert c.send("bootstrap")["quota"]["remaining"] == initial
    assert c.send("diary")["total"]["kcal"] == 0
    c.send("voice_cancel", job)
    assert c.send("voice_status", job)["status"] == "failed"
    c.send("recognize", {"text": "Двести граммов"})
    assert c.send("bootstrap")["quota"]["remaining"] == initial - 1


def test_round_one_clock_change_preserves_day_and_invalidates_profile_preview(factory):
    c = Client(factory)
    b = c.enroll()
    day = b["diary"]["id"]
    draft = c.send("profile_preview", {"profile": b["profile"], "base": b["profile_version"]})
    c.send("settings", {"clock": ["Europe/Amsterdam", -1]}, status=400)
    c.send("settings", {"clock": ["Europe/Amsterdam", 210]})
    updated = c.send("bootstrap")
    assert updated["profile"]["zone"] == "Europe/Amsterdam"
    assert updated["profile"]["boundary_minute"] == 210
    assert updated["diary"]["id"] == day
    assert updated["clock"] == b["clock"]
    assert updated["profile_version"] == b["profile_version"] + 1
    c.send(
        "profile_confirm",
        {
            "id": draft["id"],
            "version": draft["version"],
            "use_target": False,
        },
        status=400,
    )
    c.send("settings", {"clock": ["Europe/Amsterdam", 210]})
    assert c.send("bootstrap")["profile_version"] == updated["profile_version"]


def test_round_two_initial_weight_automatic_exactly_once_and_eligible(factory):
    c = Client(factory)
    c.send("bootstrap")
    c.send(
        "profile_preview",
        {"profile": {k: v for k, v in PROFILE.items() if k != "goal"}},
        status=400,
    )
    draft = c.send("profile_preview", {"profile": PROFILE})
    payload = {**refs(draft)[0], "use_target": True, "record_weight": False}
    op = uuid4().hex
    assert c.send("profile_confirm", payload, op=op) == c.send("profile_confirm", payload, op=op)
    entries = c.send("diary")["entries"]
    assert [(e["kind"], e["data"]["value"]) for e in entries] == [("weight", 75)]
    c.send("profile_confirm", payload, status=400)
    assert c.send("diary")["entries"] == entries
    other = Client(factory, OTHER)
    other.send("bootstrap")
    other.send(
        "profile_preview",
        {"profile": {**PROFILE, "birth": f"{datetime.now(UTC).year - 10}-01-01"}},
        status=400,
    )
    assert not other.send("bootstrap")["profile"]
    with factory() as db:
        assert len(list(db.scalars(select(Entry).where(Entry.kind == "weight")))) == 1


def test_weight_prompt_claim_once_per_logical_day_and_account(factory):
    from nutrium.mini_service import execute

    first, other = Client(factory), Client(factory, OTHER)
    initial = first.enroll()
    other.enroll()
    assert first.send("weight_prompt_claim", {"day": initial["diary"]["id"]}) is False
    rollover = datetime.fromisoformat(initial["clock"]["next_boundary"])

    def claim(chat, now, day=None, operation=None):
        with factory.begin() as db:
            app = TelegramDiary.for_chat(db, SETTINGS, chat, now)
            current = app.day_at(now)
            return current.id, execute(
                app, "weight_prompt_claim", {"day": day or current.id}, operation or uuid4().hex
            )

    # Midnight is not the day boundary (04:00 Moscow time).
    before = rollover - timedelta(minutes=1)
    assert claim(OWNER, before)[1] is False
    operation = uuid4().hex
    day, shown = claim(OWNER, rollover, operation=operation)
    assert shown is True
    assert claim(OWNER, rollover, operation=operation) == (day, True)
    # Dismissal is no measurement write; a new request after restart cannot claim again.
    assert claim(OWNER, rollover + timedelta(hours=1)) == (day, False)
    assert claim(OTHER, rollover)[1] is True
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, rollover + timedelta(hours=2))
        execute(app, "weight", {"value": 74.5, "day": day}, uuid4().hex)
        assert any(e.kind == "weight" for e in app.entries(app.day_at(app.now)))
        next_boundary = app.end_of(app.day_at(app.now))
    assert claim(OWNER, rollover + timedelta(hours=3))[1] is False
    assert claim(OWNER, next_boundary, day=day)[1] is False
    assert claim(OWNER, next_boundary)[1] is True
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OTHER, next_boundary)
        execute(app, "settings", {"weight_recording": False}, uuid4().hex)
    assert claim(OTHER, next_boundary)[1] is False


def test_round_two_canonical_basis_entry_template_and_legacy(factory):
    c = Client(factory)
    c.enroll()
    initial = {
        **FOOD,
        "amount": 128,
        "basis_amount": 128,
        "basis": {"kcal": 220, "protein": 12.6, "fat": 17, "carbs": 4},
    }
    draft = c.send("new_food", {"items": [initial]})
    item = draft["items"][0]
    assert item["basis_amount"] == 100 and item["basis_unit"] == "g"
    doubled = c.send("draft_update", {**refs(draft)[0], "items": [{**item, "amount": 256}]})
    assert doubled["items"][0]["basis"] == item["basis"]
    assert doubled["items"][0]["actual"] == pytest.approx(
        {k: v * 2 for k, v in initial["basis"].items()}
    )
    restored = c.send(
        "draft_update", {**refs(doubled)[0], "items": [{**doubled["items"][0], "amount": 128}]}
    )
    assert restored["items"][0]["actual"] == pytest.approx(initial["basis"])
    assert restored["items"][0]["basis"] == item["basis"]
    result = c.send("confirm_food", {**refs(restored)[0], "items": restored["items"]})
    entry = next(e for e in c.send("diary")["entries"] if e["id"] == result["ids"][0])
    editor = c.send("entry_edit", {"id": entry["id"], "version": entry["version"]})
    new_basis = {**editor["items"][0]["basis"], "protein": 10}
    changed = {**editor["items"][0], "basis": new_basis, "amount": 256}
    op = uuid4().hex
    args = {**refs(editor)[0], "items": [changed]}
    assert c.send("confirm_food", args, op=op) == c.send("confirm_food", args, op=op)
    entries = [e for e in c.send("diary")["entries"] if e["kind"] == "food"]
    assert len(entries) == 1 and entries[0]["id"] == entry["id"]
    assert entries[0]["version"] == entry["version"] + 1
    assert entries[0]["data"]["actual"] == pytest.approx(
        {"kcal": 440, "protein": 25.6, "fat": 34, "carbs": 8}
    )
    meal_id = c.send(
        "meal_save", {"food": {**item, "amount": 1, "unit": "serving", "serving_mass": 150}}
    )["id"]
    meal = next(m for m in c.send("meals") if m["id"] == meal_id)
    assert meal["food"]["basis"] == item["basis"]
    c.send(
        "meal_save",
        {"id": meal_id, "version": meal["version"], "food": {**meal["food"], "amount": 2}},
    )
    meal = next(m for m in c.send("meals") if m["id"] == meal_id)
    c.send("meal_log", {"id": meal_id, "version": meal["version"]})
    serving = next(
        e
        for e in c.send("diary")["entries"]
        if e["kind"] == "food" and e["data"]["unit"] == "serving"
    )
    assert serving["data"]["actual"] == pytest.approx({k: v * 3 for k, v in item["basis"].items()})
    # Legacy on-disk snapshot stays unchanged on read, but its editor has a stable basis.
    with factory.begin() as db:
        row = db.get(Entry, entry["id"])
        row.data = initial
    legacy = next(e for e in c.send("diary")["entries"] if e["id"] == entry["id"])
    assert legacy["data"]["actual"] == pytest.approx(initial["basis"])
    assert legacy["data"]["basis_amount"] == 100
    with factory() as db:
        assert db.get(Entry, entry["id"]).data["basis_amount"] == 128
    editor = c.send("entry_edit", {"id": legacy["id"], "version": legacy["version"]})
    op = uuid4().hex
    args = refs(editor)[0]
    assert c.send("entry_delete_edit", args, op=op) == c.send("entry_delete_edit", args, op=op)
    assert not any(e["id"] == entry["id"] for e in c.send("diary")["entries"])
    assert not any(d["id"] == editor["id"] for d in c.send("drafts"))


def test_round_two_volume_and_serving_basis(factory):
    c = Client(factory)
    c.enroll()
    volume = {**FOOD, "amount": 200, "unit": "ml", "basis_unit": "ml", "basis_amount": 200}
    draft = c.send("new_food", {"items": [volume]})
    food = draft["items"][0]
    assert food["basis_unit"] == "ml" and food["basis_amount"] == 100
    assert food["actual"] == pytest.approx(FOOD["basis"])
    c.send("draft_update", {**refs(draft)[0], "items": [{**food, "unit": "g"}]}, status=400)
    converted = c.send(
        "draft_update",
        {
            **refs(draft)[0],
            "items": [
                {**food, "unit": "serving", "amount": 2, "density": 1.5, "serving_mass": 150}
            ],
        },
    )
    assert converted["items"][0]["basis_unit"] == "g"
    assert converted["items"][0]["actual"] == pytest.approx(FOOD["basis"])
    # A legacy portion with no known mass retains its explicit per-serving basis.
    legacy = {**FOOD, "amount": 1, "unit": "serving", "basis_unit": "serving", "basis_amount": 1}
    item = c.send("new_food", {"items": [legacy]})["items"][0]
    assert item["basis_unit"] == "serving" and item["actual"] == FOOD["basis"]


def test_adolescent_onboarding_and_goal_confirmation(factory):
    c = Client(factory)
    c.send("bootstrap")
    year = datetime.now(UTC).year - 16
    profile = {**PROFILE, "birth": f"{year}-01-01", "goal": "lose"}
    draft = c.send("profile_preview", {"profile": profile})
    assert draft["preview"]["age"] == 16
    assert draft["preview"]["target"]
    ref = {"id": draft["id"], "version": draft["version"]}
    c.send("profile_confirm", {**ref, "use_target": True})
    boot = c.send("bootstrap")
    loss = boot["diary"]["target"]["kcal"]
    draft = c.send(
        "profile_preview",
        {
            "profile": {**boot["profile"], "goal": "maintain"},
            "base": boot["profile_version"],
        },
    )
    c.send("profile_confirm", {"id": draft["id"], "version": draft["version"], "use_target": True})
    goal = c.send("bootstrap")["diary"]["target"]["kcal"]
    assert goal > loss
    for pins in ({}, {"kcal": goal}):
        draft = c.send("target_preview", {"pins": pins})
        c.send("confirm", {"id": draft["id"], "version": draft["version"]})
        assert c.send("bootstrap")["diary"]["target"]["kcal"] == goal


def test_update_weight_requires_the_opened_measurement_version(factory):
    c = Client(factory)
    diary = c.enroll()["diary"]
    weight = next(entry for entry in diary["entries"] if entry["kind"] == "weight")
    body = {"day": diary["id"], "id": weight["id"], "version": weight["version"], "value": 77}
    assert c.send("weight", body) == {"ok": True}
    c.send("weight", {**body, "value": 78}, status=400)
    updated = next(entry for entry in c.send("diary")["entries"] if entry["kind"] == "weight")
    assert updated["data"]["value"] == 77


def test_feedback_keeps_multiple_screenshots_and_legacy_requests(factory):
    c = Client(factory)
    c.send("bootstrap")
    buf = BytesIO()
    Image.new("RGB", (80, 80)).save(buf, "PNG")
    image = base64.b64encode(buf.getvalue()).decode()
    c.send("feedback", {"text": "Несколько снимков", "images": [image, image]})
    c.send("feedback", {"text": "Старый клиент", "image": image})
    c.send("feedback", {"images": [image] * 6}, status=400)
    admin = Client(factory, OTHER)
    admin.send("bootstrap")
    rows = [
        admin.send("admin_feedback_detail", {"id": r["id"]}) for r in admin.send("admin_feedback")
    ]
    counts = {row["data"]["text"]: len(row["data"]["miniapp_images"]) for row in rows}
    assert counts == {"Несколько снимков": 2, "Старый клиент": 1}


@pytest.mark.parametrize("pilot", [True, False])
def test_feedback_remains_available_without_beta_tools(factory, monkeypatch, pilot):
    monkeypatch.setattr(SETTINGS, "beta_tools", False)
    monkeypatch.setattr(SETTINGS, "pilot", pilot)
    c = Client(factory)
    c.send("bootstrap")
    c.send("feedback", {"text": "Synthetic feedback"})
    with factory() as db:
        feedback = db.scalar(select(Record).where(Record.kind == "feedback"))
        assert feedback.data["audience"] == ("beta" if pilot else "ordinary")
        assert feedback.data["context"] is None


def test_feedback_list_reports_truncation_and_projects_only_metadata(factory):
    c, admin = Client(factory), Client(factory, OTHER)
    c.send("bootstrap")
    admin.send("bootstrap")
    now = datetime.now(UTC)
    newest = {
        "text": "Newest",
        "design": "A",
        "screen": "diary",
        "audience": "beta",
        "miniapp_images": ["image-a", "image-b"],
        "screenshot": "legacy-shot",
        "photos": ["legacy-photo"],
        "context": {"schema": 1},
    }
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, now)
        owner = app.owner

        def add(created, data):
            id = uuid4().hex
            db.add(Record(id=id, owner=owner, kind="feedback", key=id, created=created, data=data))
            return id

        oldest = add(now - timedelta(days=29), {"text": "Oldest"})
        expired = add(now - timedelta(days=31), {"text": "Expired"})
        empty = add(
            now - timedelta(days=1),
            {"text": "Empty attachments", "screenshot": "", "photos": [], "miniapp_images": None},
        )
        null = add(
            now - timedelta(days=1),
            {"text": "Null attachments", "screenshot": None, "photos": None},
        )
        for i in range(997):
            add(now - timedelta(days=1), {"text": str(i)})
        latest = add(now, newest)
    result = admin.send("admin_feedback", {"with_status": True})
    assert result["truncated"] is True
    items = result["items"]
    assert len(items) == 1000
    assert datetime.fromisoformat(items[0]["created"]) == now
    assert items[0] == {
        "id": latest,
        "owner": str(owner),
        "created": items[0]["created"],
        "data": {k: newest[k] for k in ("text", "design", "screen", "audience")},
        "attachments": 4,
    }
    by_id = {row["id"]: row for row in items}
    assert oldest not in by_id and expired not in by_id
    assert by_id[empty]["attachments"] == by_id[null]["attachments"] == 0
    assert admin.send("admin_feedback") == items
    assert admin.send("admin_feedback_detail", {"id": latest})["data"] == newest
    assert admin.send("admin_feedback_detail", {"id": oldest})["data"]["text"] == "Oldest"
    admin.send("admin_feedback_detail", {"id": expired}, status=400)
    admin.send("admin_feedback_delete", {"id": latest})
    result = admin.send("admin_feedback", {"with_status": True})
    assert result["truncated"] is False
    assert len(result["items"]) == 1000
    assert result["items"][-1]["id"] == oldest


def test_meal_grouping_is_opt_in_and_assignments_survive_disabling(factory):
    c = Client(factory)
    boot = c.enroll()
    plan = boot["meal_plan"]
    assert not plan["enabled"]
    assert not boot["show_meal_update"]

    day = boot["diary"]["id"]
    legacy = c.send("confirm_food", {"items": [FOOD], "day": day})["ids"][0]
    previous = boot["diary"]["previous"]
    historical = c.send("confirm_food", {"items": [FOOD], "day": previous["id"]})["ids"][0]
    with factory.begin() as db:
        db.get(Entry, historical).confirmed = datetime.fromisoformat(
            previous["date"] + "T12:00:00+03:00"
        ).astimezone(UTC)
    assert "meal_period" not in next(
        entry for entry in c.send("diary")["entries"] if entry["id"] == legacy
    )
    c.send("settings", {"meal_grouped": "true"}, status=400)
    c.send("settings", {"meal_grouped": True})
    assert c.send("bootstrap")["meal_plan"] == {**plan, "enabled": True}
    c.send(
        "settings",
        {
            "meal_plan": {
                "enabled": True,
                "periods": [{**plan["periods"][0], "share": 99}],
            }
        },
        status=400,
    )

    draft = c.send("manual_prepare", {"items": [FOOD], "day": day})[0]
    assert draft["meal_suggestion"] in {period["id"] for period in plan["periods"]}
    recorded = c.send(
        "food_review_save",
        {
            "groups": [{"id": draft["id"], "version": draft["version"]}],
            "origin": day,
            "meal_id": "snack",
        },
    )["ids"][0]
    entries = {entry["id"]: entry for entry in c.send("diary")["entries"]}
    hours, minutes = map(int, entries[legacy]["local_time"].split(":"))
    minute = hours * 60 + minutes
    expected = next(
        (p for p in reversed(plan["periods"]) if p["start"] <= minute),
        plan["periods"][-1],
    )
    assert entries[legacy]["meal_period"]["id"] == expected["id"]
    assert entries[recorded]["meal_period"]["id"] == "snack"
    previous_entries = c.send("diary", {"day": previous["id"]})["entries"]
    historical_entry = next(entry for entry in previous_entries if entry["id"] == historical)
    assert historical_entry["meal_period"] == {"id": "lunch", "name": "Обед", "time": "12:00"}
    with factory() as db:
        assert "meal_period" not in db.get(Entry, historical).data

    c.send(
        "entry_update",
        {
            "id": recorded,
            "version": entries[recorded]["version"],
            "food": FOOD,
            "meal_id": "lunch",
        },
    )
    c.send("settings", {"meal_grouped": False})
    entries = {entry["id"]: entry for entry in c.send("diary")["entries"]}
    assert entries[recorded]["meal_period"]["id"] == "lunch"
    assert c.send("bootstrap")["meal_plan"] == plan


def test_appearance_assignment_and_optional_feedback_context(factory, monkeypatch):
    assignments = iter(("A", "D"))

    def assign(options):
        assert tuple(options) == ("A", "B", "C", "D")
        return next(assignments)

    monkeypatch.setattr("nutrium.mini_service.choice", assign)
    c = Client(factory)
    initial = c.enroll()["design"]
    assert initial == "A"
    assert c.send("bootstrap")["design"] == initial
    chosen = next(d for d in "ABCD" if d != initial)
    operation = uuid4().hex
    assert c.send("appearance", {"design": chosen}, op=operation) == {"design": chosen}
    assert c.send("appearance", {"design": chosen}, op=operation) == {"design": chosen}
    c.send("appearance", {"design": "neutral"}, status=400)
    assert c.send("bootstrap")["design"] == chosen
    admin = Client(factory, OTHER)
    other = admin.send("bootstrap")["design"]
    assert other == "D"
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        app.record("mini_diagnostic", "historical", {"screen": "diary", "action": "open"})
        app.record(
            "feedback", "historical", {"text": "Historical", "context": [{"screen": "diary"}]}
        )
    c.send("event", {"screen": "diary", "action": "open"})
    c.send("feedback", {"text": "Missing attachment", "screen": "diary"})
    c.send("feedback", {"text": "Invalid attachment", "diagnostics": {"schema": 99}})
    c.send("feedback", {"text": "No attachment", "diagnostics": None})
    c.send(
        "feedback",
        {
            "text": "Sanitized",
            "diagnostics": {
                "schema": 1,
                "design": chosen,
                "screen": "settings",
                "release": "local",
                "token": "private",
                "geometry": {"viewport_width": 390, "keyboard_inset": -5},
                "telegram": {
                    "platform": "android",
                    "api_version": "9.1",
                    "raw": "private",
                    "os": "Android",
                    "client_version": "11.3.3",
                    "device_model": "Google sdk_gphone64_arm64",
                    "os_version": "14",
                    "sdk_version": 34,
                    "performance_class": "LOW",
                },
                "events": [
                    {"kind": "open", "screen": "settings", "age_seconds": 1, "text": "private"}
                ]
                * 25,
            },
        },
    )
    detail = [
        admin.send("admin_feedback_detail", {"id": r["id"]}) for r in admin.send("admin_feedback")
    ]
    rows = {r["data"]["text"]: r["data"] for r in detail}
    for text in ("No attachment", "Missing attachment", "Invalid attachment"):
        assert rows[text]["context"] is None
        assert rows[text]["screen"] is None and rows[text]["design"] is None
    assert rows["Historical"]["context"] == [{"screen": "diary"}]
    with factory() as db:
        events = db.scalars(select(Record).where(Record.kind == "mini_diagnostic")).all()
        assert [row.key for row in events] == ["historical"]
    context = rows["Sanitized"]["context"]
    assert context["design"] == chosen
    assert context["geometry"] == {"viewport_width": 390}
    assert context["telegram"] == {
        "platform": "android",
        "api_version": "9.1",
        "os": "Android",
        "client_version": "11.3.3",
        "device_model": "Google sdk_gphone64_arm64",
        "os_version": "14",
        "sdk_version": 34,
        "performance_class": "LOW",
    }
    assert len(context["events"]) == 20
    assert "private" not in str(context)
    assert admin.send("bootstrap")["design"] == other
    c.send("admin_feedback", status=400)


def test_weekly_survey_reminders_local_time_dedup_and_completion(factory):
    import asyncio
    from types import SimpleNamespace

    from nutrium.storage import Job
    from nutrium.telegram import notify
    from nutrium.weekly_survey import queue_reminder
    from nutrium.worker import eligible

    c = Client(factory)
    c.enroll()
    settings = SETTINGS.model_copy(update={"miniapp_url": "https://example.test/app"})
    # Moscow local 21:00 = 18:00 UTC. Fix the simulated enrollment time.
    start = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, start)
        app.record("mini_test", "enrolled").created = start
    due = start + timedelta(days=7)

    def enqueue(at):
        with factory.begin() as db:
            app = TelegramDiary.for_chat(db, settings, OWNER, at)
            queue_reminder(app)

    def jobs():
        with factory() as db:
            return list(
                db.scalars(
                    select(Job).where(Job.kind == "mini_survey_notice").order_by(Job.created)
                )
            )

    enqueue(due - timedelta(seconds=1))
    assert not jobs()
    enqueue(due)
    enqueue(due + timedelta(minutes=1))
    assert len(jobs()) == 1 and jobs()[0].data["initial"]
    enqueue(due + timedelta(hours=2, minutes=59))
    assert len(jobs()) == 1
    evening = due + timedelta(hours=3)
    enqueue(evening)
    enqueue(evening + timedelta(minutes=10))
    assert len(jobs()) == 2 and not jobs()[1].data["initial"]
    enqueue(evening + timedelta(days=3, hours=2))
    assert len(jobs()) == 2  # no backlog outside the delivery window
    enqueue(evening + timedelta(days=4))
    assert len(jobs()) == 3
    sent = []

    async def send_message(chat, text, reply_markup):
        sent.append((chat, text, reply_markup.inline_keyboard[0][0].web_app.url))

    first = jobs()[0]
    with factory.begin() as db:
        row = db.get(Job, first.id)
        row.status = "sending"
        row.attempts = 1
    asyncio.run(
        notify(
            factory,
            settings,
            SimpleNamespace(send_message=send_message),
            first.owner,
            first.id,
            now=lambda: due,
        )
    )
    assert len(sent) == 1 and "destination=survey" in sent[0][2] and "15–20 минут" in sent[0][1]
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, evening)
        app.record("mini_survey", "completed", {"_version": 2})
        second = db.get(Job, jobs()[1].id)
        assert not eligible(app, second)
        second.status = "sending"
    asyncio.run(
        notify(
            factory,
            settings,
            SimpleNamespace(send_message=send_message),
            first.owner,
            jobs()[1].id,
            now=lambda: evening,
        )
    )
    assert len(sent) == 1
    enqueue(evening + timedelta(days=5))
    assert len(jobs()) == 3


@pytest.mark.parametrize("completed", [False, True])
def test_survey_notice_retention_preserves_initial_invitation_and_answers(factory, completed):
    from nutrium.scheduling import sweep
    from nutrium.storage import Job

    Client(factory).enroll()
    settings = SETTINGS.model_copy(update={"miniapp_url": "https://example.test/app"})
    now = datetime.now(UTC).replace(hour=18, minute=15, second=0, microsecond=0) + timedelta(days=1)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, now)
        enrollment = app.record("mini_test", "enrolled")
        enrollment.created = now - timedelta(days=60)
        initial = f"{enrollment.id}:initial"
        old = f"{enrollment.id}:{(now - timedelta(days=30)).date()}"
        recent = f"{enrollment.id}:{(now - timedelta(days=29)).date()}"
        today = f"{enrollment.id}:{now.date()}"
        for key, age in ((initial, 53), (old, 30), (recent, 29)):
            at = now - timedelta(days=age)
            app.record("mini_survey_notice", key, {"scheduled": at.isoformat()}).created = at
        answer_key = "completed" if completed else "draft_v2"
        answers = {"_version": 2} if completed else {"answers": {"_version": 2}, "revision": 1}
        app.record("mini_survey", answer_key, answers).created = now - timedelta(days=45)

    for instant in (now, now + timedelta(minutes=5)):
        sweep(factory, settings, instant, open_diary=TelegramDiary.open)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, now)
        expected = {initial, recent} if completed else {initial, recent, today}
        assert {r.key for r in db.scalars(app.records("mini_survey_notice"))} == expected
        assert app.record("mini_survey", answer_key).data == answers
        jobs = list(db.scalars(select(Job).where(Job.kind == "mini_survey_notice")))
        assert [j.key for j in jobs] == ([] if completed else [today])


@pytest.mark.parametrize("restoration,claimed", [(False, False), (False, True), (True, False)])
def test_clear_diary_preserves_only_unsent_survey_notices(
    factory, monkeypatch, restoration, claimed
):
    import asyncio
    from types import SimpleNamespace

    from nutrium.mini_service import execute
    from nutrium.storage import Job
    from nutrium.telegram import notify
    from nutrium.weekly_survey import queue_reminder
    from nutrium.worker import claim, eligible

    Client(factory).enroll()
    settings = SETTINGS.model_copy(update={"miniapp_url": "https://example.test/app"})
    evening = datetime(2026, 12, 8, 18, tzinfo=UTC)
    initial = evening - timedelta(hours=1)
    answers = {"_version": 2, "_section": 0, "_android": False, "details": {}}
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, initial)
        enrollment = app.record("mini_test", "enrolled")
        enrollment.created = initial - timedelta(days=7)
        queue_reminder(app)
        first = db.scalar(select(Job).where(Job.kind == "mini_survey_notice"))
        first_id = first.id
        if claimed:
            first.status, first.attempts = "sending", 1
        owner, generation = app.owner, app.account.generation
        execute(app, "survey_save", {"answers": answers, "revision": 0}, uuid4().hex)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, evening)
        queue_reminder(app)
        daily = db.scalar(select(Job).where(Job.kind == "mini_survey_notice", Job.id != first_id))
        daily_id = daily.id
        app.job("mini_food", "diary-job", {"text": "discarded"})
        if restoration:
            app.clear(restoration=True)
        else:
            execute(app, "clear", {"confirm": True}, uuid4().hex)

    expected = set() if restoration else {daily_id} if claimed else {first_id, daily_id}
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, evening)
        assert app.account.generation != generation
        assert app.record("mini_test", "enrolled").id == enrollment.id
        assert app.record("mini_survey", "draft_v2").data["answers"] == answers
        queue_reminder(app)
        jobs = list(db.scalars(select(Job).where(Job.owner == owner)))
        assert {job.id for job in jobs} == expected
        assert all(job.status == "ready" and eligible(app, job) for job in jobs)
        assert len(list(db.scalars(app.records("mini_survey_notice")))) == 2

    sent = []

    async def send_message(chat, text, reply_markup):
        sent.append(chat)

    monkeypatch.setattr("nutrium.worker.now", lambda: evening)
    for key in (first_id, daily_id):
        assert claim(factory, settings, key, owner) == (
            ("mini_survey_notice", 1) if key in expected else None
        )
        asyncio.run(
            notify(
                factory,
                settings,
                SimpleNamespace(send_message=send_message),
                owner,
                key,
                now=lambda: evening,
            )
        )
    assert sent == [OWNER] * len(expected)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, evening + timedelta(days=1))
        queue_reminder(app)
        assert len(list(db.scalars(select(Job).where(Job.status == "ready")))) == 1
        app.delete_account()
    with factory() as db:
        assert not list(db.scalars(select(Job)))
        assert not list(db.scalars(select(Record).where(Record.kind == "mini_survey_notice")))


def test_admin_identity_gates_all_operations_and_costs(factory, monkeypatch):
    from nutrium.storage import ModelCost

    monkeypatch.setattr(SETTINGS, "admin_ids", str(OWNER))
    c, other = Client(factory), Client(factory, OTHER)
    c.enroll()
    other.enroll()
    assert c.send("bootstrap")["admin"]
    assert not other.send("bootstrap")["admin"]
    assert c.send("admin_status")["unlocked"]
    assert not other.send("admin_status")["unlocked"]
    # A legacy password grant cannot promote a tester.
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OTHER, datetime.now(UTC))
        app.record(
            "admin_grant", "panel", {"generation": app.account.generation, "verifier": "legacy"}
        )
    for action in (
        "admin_expenses",
        "admin_provider_stats",
        "admin_testers",
        "admin_surveys",
        "admin_feedback",
        "admin_balances",
        "admin_system_status",
        "admin_members",
        "admin_add_tester",
        "admin_login",
        "admin_logout",
        "admin_balance_set",
    ):
        other.send(action, {"chat": str(OWNER + 10), "password": "old-password"}, status=400)
    system = c.send("admin_system_status")
    assert system["oldest_ready_seconds"] >= 0
    other.send("admin_system_status", status=400)
    now = datetime.now(UTC)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, now)
        for provider, reported, estimated, result, ms in [
            ("polza", 2.5, None, "ok", 1000),
            ("nodul", 1.25, None, "ok", 2000),
            ("nodul", None, 0.5, "error", 4000),
            ("routerai", 0.75, None, "ok", 3000),
        ]:
            db.add(
                ModelCost(
                    owner=app.owner,
                    task=uuid4().hex,
                    attempt=1,
                    created=now,
                    data={
                        "provider": provider,
                        "cost_rub": reported,
                        "estimated_cost_rub": estimated,
                        "result": result,
                        "ms": ms,
                    },
                )
            )
        db.add(
            ModelCost(
                owner=None,
                task=uuid4().hex,
                attempt=1,
                created=now,
                data={"provider": "polza", "cost_rub": 1, "result": "ok"},
            )
        )
        db.add(
            ModelCost(
                owner=app.owner,
                task=uuid4().hex,
                attempt=1,
                created=now - timedelta(days=91),
                data={"provider": "polza", "cost_rub": 999, "result": "ok"},
            )
        )
    costs = c.send("admin_provider_stats")
    assert costs["polza"]["reported"] == 3.5
    assert costs["nodul"] == {
        "reported": 1.25,
        "estimated": 0.5,
        "unknown": 1,
        "estimated_count": 1,
        "calls": 2,
        "failed": 1,
        "pending": 0,
        "median_ms": 3000,
    }
    buckets = c.send("admin_expenses")["buckets"]
    assert sum(b["reported"] for b in buckets) == 5.5
    c.send("pilot_open")
    rows = c.send("admin_testers")
    own = next(t for t in rows if t["chat"] == str(OWNER))
    assert own["costs"]["polza"]["reported"] == 2.5 and own["last_open"] and own["active_days"] == 1
    assert not next(t for t in rows if t["chat"] == str(OTHER))["last_open"]
    c.send("admin_nodul_set", {"amount_pnp": 11, "operation": uuid4().hex})
    balance = c.send("admin_balances")["nodul"]
    assert balance["confirmed_pnp"] == 11
    assert balance["source"] == "estimated"
    assert balance["amount"] == 1100
    topup = {"amount_pnp": 1.5, "operation": uuid4().hex}
    other.send("admin_nodul_topup", topup, status=400)
    c.send("admin_nodul_topup", topup)
    c.send("admin_nodul_topup", topup)
    assert c.send("admin_balances")["nodul"]["amount"] == 1250
    other.send("feedback", {"text": "Protected feedback"})
    note = c.send("admin_feedback")[0]
    other.send("admin_feedback_detail", {"id": note["id"]}, status=400)
    other.send("admin_feedback_delete", {"id": note["id"]}, status=400)
    assert (
        c.send("admin_feedback_detail", {"id": note["id"]})["data"]["text"] == "Protected feedback"
    )
    c.send("admin_feedback_delete", {"id": note["id"]})
    assert not c.send("admin_feedback")
    # Removing a role affects subsequent calls, not the existing tester grant.
    monkeypatch.setattr(SETTINGS, "admin_ids", str(OTHER))
    c.send("admin_expenses", status=400)
    assert not c.send("bootstrap")["admin"]
    assert c.send("diary")["entries"]
    assert other.send("admin_status")["unlocked"]
    assert other.send("admin_expenses")


def test_pilot_statistics_use_current_cohort_and_utc_calendar_dates(factory, monkeypatch):
    from nutrium import admin_panel

    legacy, removed, not_due, unavailable, started, unopened, unregistered = range(70200, 70207)
    chats = (OWNER, OTHER, legacy, removed, not_due, unavailable, started, unopened, unregistered)
    monkeypatch.setattr(SETTINGS, "allowlist", ",".join(map(str, chats)))
    for chat in chats[:-2]:
        Client(factory, chat).enroll()
    Client(factory, unopened).send("bootstrap")
    now = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=1)
    today = now.replace(hour=0)
    with factory.begin() as db:
        for chat in chats[:-2]:
            app = TelegramDiary.for_chat(db, SETTINGS, chat, now)
            enrollment = app.record("mini_test", "enrolled")
            enrollment.created = now - timedelta(days=8 if chat != not_due else 6)
            if chat in (OWNER, removed, legacy):
                app.record("mini_survey", "completed", {"_version": 1 if chat == legacy else 2})
            if chat == started:
                app.record("mini_survey", "draft_v2", {"answers": {"_version": 2}})
            if chat == unavailable:
                app.account.settings = {**app.account.settings, "mini_age_band": "under14"}
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, now)
        for offset in range(8):
            at = today - timedelta(days=offset) + timedelta(hours=11)
            app.record("pilot_open_day", at.date().isoformat(), {}).created = at
        app.record("pilot_open", "last", {}).created = today + timedelta(minutes=1)
        # Multiple diary dates entered on one UTC day count as one active day.
        for confirmed, diary_date in (
            (today - timedelta(days=7), now),
            (today - timedelta(days=6), now),
            (today, now - timedelta(days=2)),
            (today + timedelta(hours=1), now + timedelta(days=2)),
            (today + timedelta(days=1), now),
        ):
            day = app.day_at(diary_date)
            db.add(
                Entry(
                    id=uuid4().hex,
                    owner=app.owner,
                    day=day.id,
                    config=day.config,
                    kind="food",
                    confirmed=confirmed,
                    data=FOOD,
                )
            )

    monkeypatch.setattr(
        SETTINGS, "allowlist", ",".join(str(chat) for chat in chats if chat != removed)
    )
    with factory.begin() as db:
        admin = TelegramDiary.for_chat(db, SETTINGS, OTHER, now)
        testers = {int(t["chat"]): t for t in admin_panel.testers(admin, {})}
        survey = admin_panel.surveys(admin)
        participants = {int(t["chat"]): t for t in survey["participants"]}
        assert set(testers) == set(participants) == set(chats) - {removed, unregistered}
        expected = {
            OWNER: "completed",
            OTHER: "awaiting",
            legacy: "completed_legacy",
            not_due: "not_due",
            unavailable: "unavailable",
            started: "started",
            unopened: "not_enrolled",
        }
        assert {k: t["survey"] for k, t in testers.items()} == expected
        assert {k: t["survey"] for k, t in participants.items()} == expected
        assert survey["version"] == 2
        assert {r["owner"]: r["answers"]["_version"] for r in survey["responses"]} == {
            testers[OWNER]["id"]: 2,
            testers[legacy]["id"]: 1,
        }
        assert testers[OWNER]["opened_today"]
        assert testers[OWNER]["active_days"] == 7
        assert testers[OWNER]["logging_days"] == 2
        assert testers[OWNER]["food_count"] == 5
        assert not testers[OTHER]["opened_today"]
        # Excluding a former tester is a reporting rule, not deletion.
        former = TelegramDiary.for_chat(db, SETTINGS, removed, now)
        assert former.record("mini_survey", "completed").data == {"_version": 2}


def test_admin_adds_tester_without_creating_account_or_granting_admin(
    factory, monkeypatch, tmp_path
):
    from pydantic import SecretStr

    from nutrium.storage import PilotTester, TelegramSession

    # Exercise the production policy: only ADMIN_IDS plus database grants.
    # All requests are locally signed, and no Telegram/provider requests are made.
    monkeypatch.setattr(SETTINGS, "synthetic", False)
    monkeypatch.setattr(SETTINGS, "telegram_token", SETTINGS.test_telegram_token)
    monkeypatch.setattr(SETTINGS, "allowlist", str(OWNER + 99))
    journal = tmp_path / "deletions.jsonl"
    journal.touch()
    monkeypatch.setattr(SETTINGS, "deletion_secret", SecretStr("fixture-only-secret-" * 2))
    monkeypatch.setattr(SETTINGS, "deletion_journal", str(journal))
    admin = Client(factory, OTHER)
    assert admin.send("bootstrap")["admin"]
    chat = OWNER + 99
    new = Client(factory, chat)
    new.send("bootstrap", status=403)
    for bad in ("", "@someone", "0", "-12", "1.2", str(2**52), 123, True):
        admin.send("admin_add_tester", {"chat": bad}, status=400)
    assert admin.send("admin_add_tester", {"chat": str(chat), "admin": True}) == {
        "chat": str(chat),
        "added": True,
    }
    assert not admin.send("admin_add_tester", {"chat": str(chat)})["added"]
    assert admin.send("admin_members") == [
        {"chat": str(OTHER), "admin": True, "registered": True},
        {"chat": str(chat), "admin": False, "registered": False},
    ]
    with factory() as db:
        assert db.get(PilotTester, chat) is not None
        assert db.scalar(select(TelegramSession).where(TelegramSession.chat == chat)) is None
    assert not new.enroll()["admin"]
    new.send("admin_add_tester", {"chat": str(chat + 1)}, status=400)
    new.send("admin_members", status=400)
    new.send("delete_account", {"confirm": True})
    assert not new.send("bootstrap")["admin"]


def test_former_tester_can_manage_only_existing_account_data(factory, monkeypatch, tmp_path):
    from pydantic import SecretStr

    from nutrium.storage import PilotTester, TelegramSession
    from nutrium.worker import eligible

    journal = tmp_path / "deletions.jsonl"
    journal.touch()
    monkeypatch.setattr(SETTINGS, "synthetic", False)
    monkeypatch.setattr(SETTINGS, "telegram_token", SETTINGS.test_telegram_token)
    monkeypatch.setattr(SETTINGS, "deletion_secret", SecretStr("fixture-only-secret-" * 2))
    monkeypatch.setattr(SETTINGS, "deletion_journal", str(journal))
    monkeypatch.setattr(SETTINGS, "allowlist", str(OWNER))
    admin = Client(factory, OTHER)
    admin.send("bootstrap")
    admin.send("admin_add_tester", {"chat": str(OWNER)})
    client = Client(factory)
    client.enroll()
    draft = client.send("new_food", {"items": [FOOD]})
    client.send("confirm", refs(draft)[0])
    client.send("feedback", {"text": "Synthetic retained feedback", "diagnostics": None})
    original = client.send("export")
    generation = client.generation
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        job = app.job("reminder", "synthetic", {"kind": "weight"})
        assert eligible(app, job)
        db.delete(db.get(PilotTester, OWNER))
        db.flush()
        assert app.access() == "blocked"
        assert not eligible(app, job)
    blocked = client.send("bootstrap")
    assert blocked["access"] == "blocked" and blocked["profile"] is None
    assert not blocked["admin"] and not blocked["recognition"] and not blocked["voice"]
    assert not blocked.get("diary") and not blocked.get("drafts") and not blocked["survey"]
    assert client.generation == generation
    assert client.send("export") == original
    for action, data in (
        ("diary", {}),
        ("history", {}),
        ("drafts", {}),
        ("new_food", {"items": [FOOD]}),
        ("settings", {"weight_gap": False}),
        ("clear", {"confirm": True}),
        ("feedback", {"text": "Not permitted"}),
        ("pilot_open", {}),
        ("admin_members", {}),
        ("survey_get", {}),
        ("receipt_resolve", {"id": uuid4().hex}),
    ):
        client.send(action, data, status=403)
    client.send("delete_account", {"confirm": False}, status=400)
    client.generation = uuid4().hex
    client.send("export", status=409)
    client.send("bootstrap")
    assert client.generation == generation
    assert admin.send("admin_add_tester", {"chat": str(OWNER)})["added"]
    assert client.send("bootstrap")["access"] == "paid"
    assert client.send("export") == original
    with factory.begin() as db:
        db.delete(db.get(PilotTester, OWNER))
    client.send("delete_account", {"confirm": True})
    client.send("bootstrap", status=403)
    with factory() as db:
        assert db.scalar(select(TelegramSession).where(TelegramSession.chat == OWNER)) is None
        assert not db.scalars(select(Record).where(Record.kind == "feedback")).all()


def test_nodul_balance_counter_topup_reconciliation(factory, monkeypatch):
    monkeypatch.setattr(SETTINGS, "admin_ids", f"{OWNER},{OTHER}")
    from nutrium import admin_panel
    from nutrium.storage import ModelCost

    counter = {"usage": 2.0, "reset": None, "period": "lifetime", "key": "fixture-key"}
    monkeypatch.setattr(
        admin_panel, "nodul_counter", lambda app: counter.copy() if counter else None
    )
    c, other = Client(factory), Client(factory, OTHER)
    c.enroll()
    other.enroll()
    c.send("admin_nodul_topup", {"amount_pnp": 1, "operation": uuid4().hex}, status=400)
    c.send("admin_nodul_set", {"amount_pnp": 11, "operation": uuid4().hex})
    counter["usage"] = 2.35
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        db.add(
            ModelCost(
                owner=app.owner,
                task=uuid4().hex,
                attempt=1,
                created=app.now,
                data={"provider": "nodul", "cost_rub": 20, "result": "ok"},
            )
        )
    b = other.send("admin_balances")["nodul"]
    assert b["source"] == "calculated" and b["method"] == "key"
    assert b["confirmed_pnp"] == 11
    assert b["amount_pnp"] == pytest.approx(10.65)
    op = {"amount_pnp": 2, "operation": uuid4().hex}
    other.send("admin_nodul_topup", op)
    other.send("admin_nodul_topup", op)
    assert c.send("admin_balances")["nodul"]["amount_pnp"] == pytest.approx(12.65)
    # A reset must not make previously observed spending disappear, and a
    # growing replacement counter must not be silently treated as the old one.
    counter["usage"] = 0.1
    b = c.send("admin_balances")["nodul"]
    assert b["source"] == "estimated" and b["reconcile"]
    assert b["amount_pnp"] == pytest.approx(12.65)
    counter["usage"] = 3.0
    assert c.send("admin_balances")["nodul"]["source"] == "estimated"
    other.send("admin_nodul_set", {"amount_pnp": 12, "operation": uuid4().hex})
    counter["usage"] = 3.5
    b = c.send("admin_balances")["nodul"]
    assert b["source"] == "calculated" and b["topups_pnp"] == 0
    assert b["amount_pnp"] == pytest.approx(11.5)
    # A rotated key cannot reuse the previous spending baseline.
    counter.update(key="replacement-key", usage=4.0)
    b = c.send("admin_balances")["nodul"]
    assert b["source"] == "estimated" and b["reconcile"]
    assert b["amount_pnp"] == pytest.approx(11.5)
    counter.clear()
    assert c.send("admin_balances")["nodul"]["source"] == "estimated"
    # Once the local cost history can no longer cover the baseline, the
    # estimated balance is unavailable rather than an invented amount.
    from nutrium.storage import ProviderBalanceRecord

    with factory.begin() as db:
        wallet = db.get(ProviderBalanceRecord, ("admin_nodul_balance", "wallet"))
        wallet.created = datetime.now(UTC) - timedelta(days=91)
    b = c.send("admin_balances")["nodul"]
    assert b["source"] == "unavailable" and b["reconcile"]
    assert "amount" not in b and "amount_pnp" not in b


def test_account_deletion_retains_unattributed_provider_expenses(factory):
    from nutrium.storage import ModelCost

    c, other = Client(factory), Client(factory, OTHER)
    c.enroll()
    other.enroll()
    task = uuid4().hex
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        db.add(
            ModelCost(
                owner=app.owner,
                task=task,
                attempt=1,
                created=app.now,
                data={"provider": "polza", "cost_rub": 2.5, "result": "ok"},
            )
        )
    assert other.send("admin_provider_stats")["polza"]["reported"] == 2.5
    c.send("delete_account", {"confirm": True})
    with factory() as db:
        assert db.get(ModelCost, (task, 1)).owner is None
    assert other.send("admin_provider_stats")["polza"]["reported"] == 2.5
    assert sum(b["reported"] for b in other.send("admin_expenses")["buckets"]) == 2.5
    rows = other.send("admin_testers")
    assert all(t["chat"] != str(OWNER) and not t["costs"] for t in rows)


def test_shared_wallet_and_receipts_survive_administrator_deletion(factory, monkeypatch):
    monkeypatch.setattr(SETTINGS, "admin_ids", f"{OWNER},{OTHER}")
    c, other = Client(factory), Client(factory, OTHER)
    c.enroll()
    other.enroll()
    other.send("admin_balance_set", {"provider": "polza", "amount": 100})
    c.send("admin_balance_set", {"provider": "polza", "amount": 200})
    c.send("admin_nodul_set", {"amount_pnp": 10, "operation": uuid4().hex})
    topup = {"amount_pnp": 2, "operation": uuid4().hex}
    c.send("admin_nodul_topup", topup)
    c.send("delete_account", {"confirm": True})
    balances = other.send("admin_balances")
    assert balances["polza"]["amount"] == 200
    assert balances["nodul"]["amount_pnp"] == 12
    other.send("admin_nodul_topup", topup)
    other.send("admin_nodul_topup", {**topup, "amount_pnp": 3}, status=400)
    assert other.send("admin_balances")["nodul"]["amount_pnp"] == 12
    other.send("admin_nodul_topup", {"amount_pnp": 1, "operation": uuid4().hex})
    assert other.send("admin_balances")["nodul"]["amount_pnp"] == 13
