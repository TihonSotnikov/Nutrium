"""Round 05 contracts through real draft and notification workflows."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_miniapp_stage2 import OWNER, PROFILE, SETTINGS, Client, refs, run_food_job

from nutrium import mini_recognition, worker
from nutrium.domain import ProfileData, RuleError
from nutrium.integrations import Outcome
from nutrium.mini_service import goal_estimate
from nutrium.recognition import Label, parse_mini_food, recover_mini_label
from nutrium.scheduling import next_report, queue_due, request_report
from nutrium.storage import Job, Record
from nutrium.telegram_identity import TelegramDiary


def test_calendar_goal(factory):
    c = Client(factory)
    c.send("bootstrap")
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        profile = ProfileData.model_validate(
            {**PROFILE, "goal": "gain", "goal_weight": 80, "goal_months": 1}
        )
        estimate = goal_estimate(app, profile, datetime(2026, 1, 31).date())
        assert estimate == {"date": "2026-02-28", "pace": 1.25, "weight": 75}
        with pytest.raises(RuleError):
            goal_estimate(
                app, profile.model_copy(update={"goal": "lose"}), datetime(2026, 1, 31).date()
            )
        assert (
            goal_estimate(
                app, profile.model_copy(update={"goal_weight": None}), datetime(2026, 1, 31).date()
            )
            is None
        )
    d = c.send("profile_preview", {"profile": profile.model_dump(mode="json")})
    assert d["preview"]["profile"]["pace"] > 0
    assert d["preview"]["target"]


@pytest.mark.parametrize(
    "fields,expected",
    [
        (
            {
                "package_volume": 950,
                "packages_consumed": 1,
                "density": 1.03,
                "density_estimated": True,
            },
            518.605,
        ),
        ({"package_volume": 950, "packages_consumed": 0.5, "basis_unit": "ml"}, 251.75),
        ({"package_mass": 200, "packages_consumed": 2}, 212),
        ({"package_mass": 200, "packages_consumed": 0.25}, 26.5),
        (
            {
                "nutrition_source": "user",
                "basis_amount": 83,
                "consumed_amount": 83,
                "consumed_unit": "g",
                "energy": 167,
            },
            167,
        ),
        (
            {
                "basis_amount": 1,
                "basis_unit": "serving",
                "energy": 71.4,
                "consumed_amount": 6,
                "consumed_unit": "serving",
            },
            428.4,
        ),
        (
            {
                "basis_amount": 1,
                "basis_unit": "serving",
                "energy": 142.8,
                "serving_pieces": 2,
                "consumed_amount": 6,
                "consumed_unit": "serving",
            },
            428.4,
        ),
        (
            {
                "basis_amount": 950,
                "basis_unit": "ml",
                "package_volume": 950,
                "packages_consumed": 1,
            },
            53,
        ),
        (
            {
                "basis_amount": 1,
                "basis_unit": "serving",
                "serving_mass": 30,
                "consumed_amount": 3,
                "consumed_unit": "serving",
            },
            159,
        ),
        (
            {
                "basis_amount": 1,
                "basis_unit": "serving",
                "serving_volume": 250,
                "consumed_amount": 500,
                "consumed_unit": "ml",
            },
            106,
        ),
        (
            {
                "consumed_amount": 200,
                "consumed_unit": "ml",
                "package_mass": 103,
                "package_volume": 100,
            },
            109.18,
        ),
        (
            {
                "basis_unit": "serving",
                "basis_amount": 1,
                "serving_mass": 120,
                "serving_volume": 100,
                "consumed_amount": 150,
                "consumed_unit": "ml",
            },
            79.5,
        ),
        ({"target_nutrient": "protein", "target_amount": 20, "protein": 25}, 42.4),
    ],
)
def test_independent_label_basis_and_consumption(factory, monkeypatch, fields, expected):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    raw = {
        "name": "Тестовый продукт",
        "energy": 53,
        "protein": 3,
        "fat": 2.5,
        "carbs": 4.7,
        "basis_amount": 100,
        "basis_unit": "g",
        "nutrition_source": "label",
        **fields,
    }
    candidate = {"kind": "label", "label": raw}
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(
            parse_mini_food({"candidates": [candidate]}), {"result": "ok", "cost_rub": 0}
        ),
    )
    c.send(
        "recognize", {"text": "Шесть штук" if fields.get("serving_pieces") else "Тестовый продукт"}
    )
    run_food_job(factory)
    (draft,) = c.send("drafts")
    assert not draft.get("error") and not draft.get("question")
    (food,) = draft["items"]
    assert food["actual"]["kcal"] == pytest.approx(expected)
    if fields.get("density_estimated"):
        assert any("Плотность продукта оценена" in note for note in draft["uncertainty"])
        assert draft["label_source"]["basis_amount"] == 100
        assert draft["label_source"]["basis_unit"] == "g"
    if fields.get("target_nutrient"):
        assert food["actual"]["protein"] == pytest.approx(20)
    c.send("food_review_save", {"groups": refs(draft)})
    (entry,) = [e for e in c.send("diary")["entries"] if e["kind"] == "food"]
    assert entry["data"]["actual"]["kcal"] == pytest.approx(expected)


@pytest.mark.parametrize(
    "resolution",
    [
        "automatic",
        "unrelated_kj",
        "from_macros",
        "catalogue_refinement",
        "manual_override",
        "unresolved",
        "fresh_photo",
        "user_text",
    ],
)
def test_label_energy_preview_and_save(factory, monkeypatch, resolution):
    import base64
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    automatic = resolution in ("automatic", "manual_override", "catalogue_refinement")
    original = {
        "name": "Тестовые сушёные фрукты",
        "energy": 1319,
        "energy_kj": 1337 if automatic else None,
        "protein": 2,
        "fat": 0.5,
        "carbs": 77 if automatic else None,
        "basis_amount": 100,
        "basis_unit": "g",
        "package_mass": 108,
        "packages_consumed": 1,
        "nutrition_source": "label",
    }
    if resolution == "unrelated_kj":
        original.update(energy=410, energy_kj=1337, carbs=77)
    elif resolution == "from_macros":
        original.update(carbs=77)
    candidate = {"kind": "label", "label": original}
    catalogue = Label(name=original["name"], energy=360, nutrition_source="catalogue")
    refinement_calls = []

    def model(settings, kind, payload, **kwargs):
        raw = {"candidates": [candidate]}
        if resolution == "catalogue_refinement":
            if payload["catalogue"]:
                refinement_calls.append(payload["catalogue"])
                raw = {"candidates": [{**candidate, "label": {**original, "energy_kj": None}}]}
            else:
                raw["visible_barcodes"] = ["4601234567893"]
        return Outcome(parse_mini_food(raw), {"result": "ok", "cost_rub": 0})

    monkeypatch.setattr(mini_recognition, "polza", model)

    def photo():
        image = BytesIO()
        Image.new("RGB", (40, 40), "white").save(image, format="JPEG")
        return base64.b64encode(image.getvalue()).decode()

    def recognize(data):
        c.send("recognize", data)
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        kind, attempt = worker.claim(factory, SETTINGS, key, owner)
        assert kind == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key, attempt)
        (draft,) = c.send("drafts")
        assert not draft.get("error")
        return draft

    def diary_foods():
        return [entry for entry in c.send("diary")["entries"] if entry["kind"] == "food"]

    initial = {"text": "Съел всю упаковку"}
    if resolution == "catalogue_refinement":
        monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)
        initial["photos"] = [photo()]
        monkeypatch.setattr(mini_recognition, "product_lookup", lambda *a: (catalogue, {}))
    draft = recognize(initial)
    if resolution == "catalogue_refinement":
        assert not refinement_calls
    assert not diary_foods()
    if resolution == "unrelated_kj":
        assert not draft.get("question") and not draft["uncertainty"]
        expected = 410 * 1.08
    elif resolution == "from_macros":
        assert not draft.get("question")
        (notice,) = draft["uncertainty"]
        assert "Калорийность оценена по БЖУ" in notice
        assert draft["label_source"]["estimated_fields"] == ["kcal"]
        expected = 320.5 * 1.08
    elif not automatic:
        assert "1319 ккал" in draft["question"]
        assert draft["pending"]["nutrition"] == {
            "kcal": None,
            "protein": 2,
            "fat": 0.5,
            "carbs": None,
        }
        assert draft["pending"]["amount"] == 108
        c.send("food_review_save", {"groups": refs(draft)}, status=400)
        if resolution == "unresolved":
            candidate["label"] = {**original, "energy": 320, "energy_kj": None}
            repeated = recognize({**refs(draft)[0], "text": "оставьте 108 г"})
            assert repeated["question"] == draft["question"]
            assert not diary_foods()
            return
        candidate["label"] = {**original, "energy": 320, "carbs": 77}
        data = {**refs(draft)[0], "text": "В 100 г 320 килокалорий, 77 г углеводов"}
        if resolution == "fresh_photo":
            data.update(text="Вот этикетка", photos=[photo()])
        else:
            candidate["nutrition_correction"] = {
                "basis_amount": 100,
                "basis_unit": "g",
                "basis_quote": "В 100 г",
                "fields": {
                    "kcal": {"value": 320, "quote": "320 килокалорий"},
                    "carbs": {"value": 77, "quote": "77 г углеводов"},
                },
            }
        draft = recognize(data)
        assert not draft.get("question")
        assert "energy_conflict" not in draft["label_source"]
        assert draft["items"][0]["actual"]["kcal"] == pytest.approx(345.6)
        expected = 345.6
    else:
        assert not draft.get("question") and not draft.get("pending")
        (food,) = draft["items"]
        assert food["actual"]["kcal"] == pytest.approx(1337 / 4.184 * 1.08)
        (notice,) = draft["uncertainty"]
        assert "1337 кДж ≈ 319,55 ккал на 100 г" in notice and "1319 ккал" in notice
        draft = c.send("draft_update", {**refs(draft)[0], "items": [{**food, "amount": 54}]})
        assert draft["uncertainty"] == [notice]
        assert draft["items"][0]["actual"]["kcal"] == pytest.approx(1337 / 4.184 * 0.54)
        expected = 1337 / 4.184 * 0.54
        if resolution == "manual_override":
            (food,) = draft["items"]
            food["basis"]["protein"] = 4
            draft = c.send("draft_update", {**refs(draft)[0], "items": [food]})
            assert draft["uncertainty"] == [notice]
            assert draft["label_source"]["nutrition_source"] == "user"
            (food,) = draft["items"]
            food["basis"]["kcal"] = 333
            candidate["label"] = {
                **original,
                "protein": 4,
                "consumed_amount": 54,
                "consumed_unit": "g",
                "packages_consumed": None,
            }
            draft = recognize({**refs(draft)[0], "review_items": [food], "text": "Порция 54 г"})
            assert not draft["uncertainty"] and "energy_conflict" not in draft["label_source"]
            assert draft["label_source"]["nutrition"]["kcal"] == 333
            expected = 333 * 0.54

    c.send("food_review_save", {"groups": refs(draft)})
    (entry,) = diary_foods()
    assert entry["data"]["actual"]["kcal"] == pytest.approx(expected)


def test_label_source_priority_and_package_metadata():
    catalog = Label(
        name="Milk",
        energy=53 / 9.5,
        protein=3 / 9.5,
        fat=2.5 / 9.5,
        carbs=4.7 / 9.5,
        package_volume=950,
        nutrition_source="catalogue",
    )
    raw = {
        "name": "Молоко",
        "energy": 53,
        "protein": 3,
        "fat": 2.5,
        "carbs": 4.7,
        "basis_amount": 100,
        "basis_unit": "g",
        "nutrition_source": "label",
        "packages_consumed": 1,
        "density": 1.03,
        "density_estimated": True,
    }

    def merged(**updates):
        return (
            mini_recognition.preserve_catalogue(
                parse_mini_food(
                    {
                        "candidates": [
                            {"kind": "label", "catalogue_ref": 0, "label": {**raw, **updates}}
                        ]
                    }
                ),
                [catalog],
            )
            .candidates[0]
            .label.pending()
        )

    actual = merged()
    assert actual["name"] == "Молоко"
    assert actual["nutrition"] == {"kcal": 53, "protein": 3, "fat": 2.5, "carbs": 4.7}
    assert actual["basis_amount"] == 100 and actual["basis_unit"] == "g"
    assert actual["amount"] == 950 and actual["unit"] == "ml" and actual["density"] == 1.03
    assert merged(nutrition_source="estimate")["nutrition"]["kcal"] == pytest.approx(53 / 9.5)
    assert merged(nutrition_source="user")["nutrition"]["kcal"] == 53
    assert merged(fat=None)["nutrition"]["fat"] is None
    assert Label(name="Сок", energy=40, package_volume=1000).pending()["amount"] is None
    assert (
        recover_mini_label(
            Label(
                name="Сыр",
                energy=350,
                protein=None,
                fat=26,
                carbs=4,
                target_nutrient="protein",
                target_amount=20,
            ).pending()
        )["amount"]
        == 80
    )


def test_fresh_label_replaces_conflicting_catalogue_not_user_evidence(factory, monkeypatch):
    import base64
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    original = {
        "name": "Молоко",
        "energy": 53 / 9.5,
        "protein": 3 / 9.5,
        "fat": 2.5 / 9.5,
        "carbs": 4.7 / 9.5,
        "basis_amount": 100,
        "basis_unit": "g",
        "consumed_amount": 950,
        "consumed_unit": "g",
        "nutrition_source": "catalogue",
    }
    corrected = {
        **original,
        "energy": 53,
        "protein": 3,
        "fat": 2.5,
        "carbs": 4.7,
        "nutrition_source": "label",
    }
    responses = iter([original, corrected, corrected])
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(
            parse_mini_food({"candidates": [{"kind": "label", "label": next(responses)}]}),
            {"result": "ok", "cost_rub": 0},
        ),
    )

    def run(data):
        c.send("recognize", data)
        run_food_job(factory)
        return c.send("drafts")[0]

    draft = run({"text": "Молоко"})
    assert draft["items"][0]["actual"]["kcal"] == pytest.approx(53)
    failed = run({**refs(draft)[0], "text": "Уточни"})
    assert failed.get("error") and failed["items"] == draft["items"]
    photo = BytesIO()
    Image.new("RGB", (100, 100), "white").save(photo, "JPEG")
    fixed = run({**refs(failed)[0], "photos": [base64.b64encode(photo.getvalue()).decode()]})
    assert not fixed.get("error") and fixed["items"][0]["actual"]["kcal"] == pytest.approx(503.5)
    assert fixed["label_source"]["nutrition_source"] == "label"


def test_partial_catalogue_and_label():
    known = Label(name="Трайфл", energy=224, protein=5.94, carbs=39.03)
    candidate = parse_mini_food(
        {
            "candidates": [
                {
                    "kind": "label",
                    "catalogue_ref": 0,
                    "label": {
                        "name": "Трайфл",
                        "energy": 999,
                        "protein": 999,
                        "fat": 4.75,
                        "carbs": 999,
                        "consumed_amount": 40,
                    },
                }
            ]
        }
    )
    item = mini_recognition.preserve_catalogue(candidate, [known]).candidates[0]
    assert item.label.pending()["nutrition"] == {
        "kcal": 224,
        "protein": 5.94,
        "fat": 4.75,
        "carbs": 39.03,
    }
    assert item.estimated_fields == ["fat"]
    assert item.label.consumed_amount == 40
    item = mini_recognition.preserve_catalogue(None, [known]).candidates[0]
    assert item.label.consumed_amount is None
    assert item.label.fat is None
    name_only = Label(name="Трайфл")
    assert mini_recognition.preserve_catalogue(candidate, [name_only]).candidates[
        0
    ].estimated_fields == ["kcal", "protein", "fat", "carbs"]
    assert (
        recover_mini_label(Label(name="Продукт", energy=100, protein=5, fat=4).pending())[
            "nutrition"
        ]["carbs"]
        == 11
    )
    assert (
        recover_mini_label(Label(name="Продукт", energy=1, protein=5, fat=4).pending())[
            "nutrition"
        ]["carbs"]
        is None
    )
    assert (
        recover_mini_label(Label(name="Продукт", energy=1000, protein=5, fat=4).pending())[
            "nutrition"
        ]["carbs"]
        is None
    )
    assert (
        recover_mini_label(Label(name="Продукт", energy=100, protein=5).pending())["nutrition"][
            "carbs"
        ]
        is None
    )


@pytest.mark.parametrize(
    "scenario",
    [
        "timeout_then_success",
        "three_timeouts",
        "connection_then_success",
        "two_failures_then_success",
        "cancel_during_delay",
        "permanent_error",
        "output_limit",
        "cancel",
        "provider_limit",
    ],
)
def test_recognition_transient_retry(factory, monkeypatch, scenario):
    import base64
    from io import BytesIO

    import httpx
    from PIL import Image
    from test_miniapp_stage2 import FOOD

    from nutrium.integrations import polza
    from nutrium.storage import Draft, ModelCost

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    if scenario == "provider_limit":
        monkeypatch.setattr(SETTINGS, "provider_calls_per_account", 1)
    c = Client(factory)
    c.enroll()
    photo = BytesIO()
    Image.new("RGB", (100, 100), "white").save(photo, "JPEG")
    draft = c.send(
        "recognize", {"text": "Сыр 250 г", "photos": [base64.b64encode(photo.getvalue()).decode()]}
    )
    calls = []
    delays = []

    def delay(seconds):
        delays.append(seconds)
        if scenario == "cancel_during_delay":
            c.send("draft_cancel", refs(draft)[0])

    monkeypatch.setattr(mini_recognition, "sleep", delay)

    def transport(request):
        calls.append(request.content)
        if scenario == "cancel":
            c.send("draft_cancel", refs(draft)[0])
            raise httpx.ReadTimeout("synthetic timeout")
        if (
            len(calls) == 1
            or scenario == "three_timeouts"
            or (scenario == "two_failures_then_success" and len(calls) < 3)
        ):
            if scenario == "permanent_error":
                return httpx.Response(400, json={})
            if scenario == "output_limit":
                return httpx.Response(200, json={"choices": [{"finish_reason": "length"}]})
            if scenario == "connection_then_success":
                raise httpx.ConnectError("synthetic disconnect")
            raise httpx.ReadTimeout("synthetic timeout")
        import json

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {"candidates": [{"kind": "food", "foods": [FOOD]}]}
                            )
                        },
                    }
                ]
            },
        )

    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda settings, category, payload, image=None: polza(
            settings, category, payload, image, transport=httpx.MockTransport(transport)
        ),
    )

    _, key = run_food_job(factory)
    expected_calls = (
        3
        if scenario in ("two_failures_then_success", "three_timeouts")
        else 2
        if scenario in ("timeout_then_success", "connection_then_success")
        else 1
    )
    assert len(calls) == expected_calls
    assert all(call == calls[0] for call in calls)
    expected_delays = (
        [5, 20]
        if expected_calls == 3
        else [5]
        if expected_calls == 2 or scenario in ("provider_limit", "cancel_during_delay")
        else []
    )
    assert delays == expected_delays
    with factory() as db:
        costs = list(db.scalars(select(ModelCost).where(ModelCost.task == key)))
        assert len(costs) == expected_calls
        assert all(cost.data["result"] != "started" for cost in costs)
        quota = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(quota) == 1
    assert c.send("diary")["total"]["kcal"] == 0
    result = c.send("drafts", {"waiting_for": refs(draft)[0]})
    if scenario in ("cancel", "cancel_during_delay"):
        assert result == []
        return
    (review,) = result
    assert not review["processing"] and review["id"] == draft["id"]
    if scenario in ("timeout_then_success", "connection_then_success", "two_failures_then_success"):
        assert not review.get("error") and len(review["items"]) == 1
    else:
        assert review["error"] and review["retry_available"] and not review["items"]
        if scenario == "three_timeouts":
            assert "слишком много времени" in review["error"]
        with factory() as db:
            saved = db.get(Draft, draft["id"])
            assert saved.data["input_text"] == "Сыр 250 г" and saved.data["media"]
            assert (
                db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "released"
            )
        if scenario != "three_timeouts":
            return
        # A manual retry sends the retained input without a new upload.
        monkeypatch.setattr(
            mini_recognition,
            "polza",
            lambda *a, **k: Outcome(
                parse_mini_food({"candidates": [{"kind": "food", "foods": [FOOD]}]}),
                {"result": "ok", "cost_rub": 0},
            ),
        )
        c.send("recognize", {**refs(review)[0], "retry": True})
        run_food_job(factory)
        (review,) = c.send("drafts")
        assert not review.get("error") and len(review["items"]) == 1
    c.send("food_review_save", {"groups": refs(review)})
    assert len([e for e in c.send("diary")["entries"] if e["kind"] == "food"]) == 1
    with factory() as db:
        quota = list(db.scalars(select(Record).where(Record.kind == "quota")))
        assert len(quota) == 1 and quota[0].data["state"] == "charged"


@pytest.mark.parametrize(
    "scenario,decoded,found,barcode_only",
    [
        ("paused_only", True, False, True),
        ("paused_mixed", True, False, False),
        ("optical_found", True, True, True),
        ("name_only", True, True, True),
        ("partial_nutrition", True, True, True),
        ("unnamed_catalogue", True, True, True),
        ("digits_found", False, True, True),
        ("packaging_fallback", True, False, False),
        ("missing_optical", True, False, True),
        ("missing_digits", False, False, True),
        ("invalid_digits", False, False, True),
        ("unreadable", False, False, True),
    ],
)
def test_mini_barcode_fallback(factory, monkeypatch, scenario, decoded, found, barcode_only):
    import base64
    from io import BytesIO

    import zxingcpp
    from PIL import Image, ImageDraw

    from nutrium.integrations import image_data
    from nutrium.storage import ModelCost

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    code = "4006381333931"
    if decoded:
        img = Image.fromarray(
            zxingcpp.write_barcode_to_image(
                zxingcpp.create_barcode(code, zxingcpp.BarcodeFormat.EAN13), scale=4
            )
        )
    else:
        img = Image.new("RGB", (640, 200), "white")
        ImageDraw.Draw(img).text((40, 100), code, fill="black")
    encoded = BytesIO()
    img.save(encoded, "JPEG")
    raw = encoded.getvalue()
    paused = scenario.startswith("paused_")
    if paused:
        monkeypatch.setattr(SETTINGS, "catalog_enabled", True)
        monkeypatch.setattr(
            "nutrium.integrations.zxingcpp.read_barcodes", lambda *a, **k: pytest.fail("scan")
        )
    else:
        monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)
    assert image_data(raw)[1] == ([code] if decoded and not paused else [])

    known = Label(name="Сыр", energy=350, protein=25, fat=26, carbs=4)
    if scenario == "name_only":
        known = Label(name="Тестовый напиток", nutrition_source="catalogue", package_volume=450)
    elif scenario == "partial_nutrition":
        known = Label(name="Сыр", energy=350, protein=25, carbs=4)
    elif scenario == "unnamed_catalogue":
        known = Label(name="Продукт по штрихкоду", energy=350)
    looked_up, calls = [], []

    def catalog(settings, value):
        looked_up.append(value)
        if scenario == "digits_found" and value == "5901234123457":
            return None, "missing"
        assert value == code
        return (known, "found") if found else (None, "missing")

    def provider(settings, category, payload, image=None):
        calls.append(payload)
        assert image and category == "mini_food"
        codes = (
            []
            if scenario == "unreadable"
            else ["4006381333932"]
            if scenario == "invalid_digits"
            else ["5901234123457", code]
            if scenario == "digits_found"
            else [code]
        )
        if payload.get("catalogue"):
            assert payload["catalogue"][0]["barcode"] == code
            # Catalogue nutrition must win over the model's conflicting numbers.
            candidate = {
                "kind": "label",
                "catalogue_ref": 0,
                "label": {
                    "name": "Сыр",
                    "energy": 999,
                    "protein": 99,
                    "fat": 2,
                    "carbs": 5,
                    "consumed_amount": 80,
                    "consumed_unit": "g",
                },
            }
            if scenario == "name_only":
                candidate["label"] = {
                    "name": known.name,
                    "energy": 40,
                    "protein": 0.4,
                    "fat": 0,
                    "carbs": 3,
                    "basis_amount": 100,
                    "basis_unit": "ml",
                    "consumed_amount": 450,
                    "consumed_unit": "ml",
                    "nutrition_source": "estimate",
                }
        elif not barcode_only:
            candidate = {
                "kind": "label",
                "label": {
                    **known.model_dump(mode="json"),
                    "consumed_amount": 80,
                    "consumed_unit": "g",
                },
            }
        else:
            candidate = {"kind": "unsupported"}
        return Outcome(
            parse_mini_food(
                {"candidates": [candidate], "visible_barcodes": codes, "barcode_only": barcode_only}
            ),
            {"result": "ok", "cost_rub": 0},
        )

    monkeypatch.setattr(mini_recognition, "product_lookup", catalog)
    monkeypatch.setattr(mini_recognition, "polza", provider)
    c.send(
        "recognize",
        {
            "photos": [base64.b64encode(raw).decode()],
            "text": "450 мл"
            if scenario == "name_only"
            else "80 г"
            if found or not barcode_only
            else "",
        },
    )
    _, key = run_food_job(factory)
    rows = c.send("drafts")
    assert len(rows) == 1 and not rows[0]["processing"]
    draft = rows[0]
    expected = [] if scenario in ("invalid_digits", "unreadable") else [code]
    if scenario == "digits_found":
        expected.insert(0, "5901234123457")
    assert looked_up == ([] if paused else expected)
    assert len(calls) == (2 if found and not decoded else 1)
    if paused:
        assert not {"catalogue", "known_barcodes"} & calls[0].keys()
        if barcode_only:
            assert "временно недоступно" in draft["error"]
            assert not draft["retry_available"]
    else:
        assert calls[0]["known_barcodes"] == ([code] if decoded else [])
    if scenario in ("name_only", "partial_nutrition"):
        assert not draft.get("error") and len(draft["items"]) == 1
        assert not draft.get("question")
        source = draft["label_source"]
        if scenario == "name_only":
            assert source["basis_unit"] == "ml" and source["density"] is None
            assert source["package_volume"] == 450
            assert source["nutrition_source"] == "estimate"
            assert set(source["estimated_fields"]) == {"kcal", "protein", "fat", "carbs"}
            expected = {"kcal": 180, "protein": 1.8, "fat": 0, "carbs": 13.5}
        else:
            assert source["estimated_fields"] == ["fat"]
            expected = {"kcal": 280, "protein": 20, "fat": 1.6, "carbs": 3.2}
        assert draft["items"][0]["actual"] == pytest.approx(expected)
        assert any("Приблизительно оценены:" in note for note in draft["uncertainty"])
    elif (found and scenario != "unnamed_catalogue") or not barcode_only:
        assert not draft.get("error") and len(draft["items"]) == 1
        assert draft["items"][0]["actual"] == pytest.approx(
            {"kcal": 280, "protein": 20, "fat": 20.8, "carbs": 3.2}
        )
    else:
        assert "Сфотографируйте этикетку с пищевой ценностью." in draft["error"]
        assert not draft["items"]
    assert not [entry for entry in c.send("diary")["entries"] if entry["kind"] == "food"]
    with factory() as db:
        assert len(list(db.scalars(select(ModelCost).where(ModelCost.task == key)))) == len(calls)


@pytest.mark.parametrize("estimated", [True, False])
def test_portion_estimate_is_marked_until_measured(factory, monkeypatch, estimated):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    food = {
        "name": "Чай с молоком 3,5%",
        "amount": 250 if estimated else 300,
        "unit": "ml",
        "basis_amount": 100,
        "basis_unit": "ml",
        "basis": {"kcal": 15.5, "protein": 0.75, "fat": 0.875, "carbs": 1.18},
    }
    candidate = {"kind": "food", "foods": [food]}
    if estimated:
        candidate.update(
            estimated=True,
            uncertainty="portion",
        )
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *args, **kwargs: Outcome(
            parse_mini_food({"candidates": [candidate]}), {"result": "ok", "cost_rub": 0}
        ),
    )
    c.send(
        "recognize",
        {"text": "Чай с молоком 3,5%, молоко 25%" + ("" if estimated else ", всего 300 мл")},
    )
    run_food_job(factory)
    rows = c.send("drafts")
    assert len(rows) == 1 and not rows[0].get("error") and not rows[0].get("question")
    draft = rows[0]
    assert len(draft["items"]) == 1
    assert draft["items"][0]["amount"] == food["amount"]
    assert draft["items"][0]["actual"]["kcal"] == pytest.approx(food["amount"] * 0.155)
    assert draft["portion_estimated"] is estimated
    assert not draft["uncertainty"]
    updated = c.send(
        "draft_update",
        {
            "id": draft["id"],
            "version": draft["version"],
            "items": [{**food, "amount": 280}],
        },
    )
    assert not updated["portion_estimated"]


def test_label_missing_name_and_explicit_correction(factory, monkeypatch):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    label = {
        "name": "Трайфл с креветкой",
        "energy": 198,
        "protein": 6.4,
        "fat": 19.2,
        "carbs": 3,
        "consumed_amount": 109,
    }
    unnamed = {"energy": 224, "protein": 5.94, "fat": 4.75, "carbs": 39.03, "consumed_amount": 40}
    results = iter([unnamed, label, {**label, "carbs": 23, "protein": 70}, {**label, "carbs": 23}])
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(
            parse_mini_food({"candidates": [{"kind": "label", "label": next(results)}]}),
            {"result": "ok", "cost_rub": 0},
        ),
    )

    def process(data):
        c.send("recognize", data)
        run_food_job(factory)
        return c.send("drafts")[0]

    d = process({"text": "40 грамм с этикетки"})
    assert d["pending"]["name"] == "Нет названия"
    assert d["pending"]["amount"] == 40
    assert d["pending"]["nutrition"] == {"kcal": 224, "protein": 5.94, "fat": 4.75, "carbs": 39.03}
    food = {
        "name": "Десерт",
        "amount": 40,
        "unit": "g",
        "basis_amount": 100,
        "basis_unit": "g",
        "basis": d["pending"]["nutrition"],
    }
    d = c.send("draft_update", {**refs(d)[0], "items": [food]})
    assert d["items"][0]["actual"]["kcal"] == pytest.approx(89.6)
    c.send("draft_cancel", refs(d)[0])
    d = process({"text": "109 г"})
    correction = "На этикетке на 100 г указано 23 г углеводов. Исправь неверные 3 г."
    failed = process({**refs(d)[0], "text": correction})
    assert failed["error"]
    assert failed["items"] == d["items"]
    corrected = process({**refs(failed)[0], "text": correction})
    assert not corrected.get("error")
    assert corrected["items"][0]["actual"]["carbs"] == pytest.approx(25.07)
    assert corrected["items"][0]["basis"]["protein"] == 6.4
    c.send("confirm_food", {**refs(corrected)[0], "items": corrected["items"]})
    assert next(e for e in c.send("diary")["entries"] if e["kind"] == "food")["data"]["actual"][
        "carbs"
    ] == pytest.approx(25.07)


@pytest.mark.parametrize("speech", [False, True])
def test_review_nutrition_correction_preserves_unmentioned_fields(factory, monkeypatch, speech):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    original = {
        "name": "Напиток",
        "energy": 57.58,
        "protein": 0.4,
        "fat": 0,
        "carbs": 4.24,
        "basis_amount": 100,
        "basis_unit": "ml",
        "consumed_amount": 450,
        "consumed_unit": "ml",
        "nutrition_source": "catalogue",
    }
    basis_quote = "В ста миллилитрах продукции" if speech else "В 100 мл продукции"
    energy_quote = "сорок килокалорий" if speech else "40 килокалорий"
    carbs_quote = "углеводов три грамма" if speech else "углеводов 3 грамма"
    transcript = f"{basis_quote} {energy_quote}, {carbs_quote}."
    patch = {
        "basis_amount": 100,
        "basis_unit": "ml",
        "basis_quote": basis_quote,
        "fields": {
            "kcal": {"value": 40, "quote": energy_quote},
            "carbs": {"value": 3, "quote": carbs_quote},
        },
    }
    # Deliberately wrong unmentioned fields and portion in the model's full
    # label must not leak into the authoritative server-side corrected card.
    wrong = {
        **original,
        "energy": 99,
        "protein": 99,
        "fat": 10,
        "carbs": 99,
        "consumed_amount": 100,
    }
    initial = {"kind": "label", "label": original, "estimated_fields": ["kcal", "carbs", "protein"]}
    change = {"kind": "label", "label": wrong, "nutrition_correction": patch}
    forged = {
        **change,
        "nutrition_correction": {
            **patch,
            "fields": {"fat": {"value": 10, "quote": "жиров 10 граммов"}},
        },
    }
    portion_total = {
        **change,
        "nutrition_correction": {
            "basis_amount": 450,
            "basis_unit": "ml",
            "basis_quote": "во всей порции 450 мл",
            "fields": {"kcal": {"value": 225, "quote": "225 ккал"}},
        },
    }
    responses = iter(
        [
            initial,
            forged,
            change,
            portion_total,
            {"kind": "unsupported", "answer": "Калорийность указана на 100 мл или на всю порцию?"},
        ]
    )
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(
            parse_mini_food({"candidates": [next(responses)]}), {"result": "ok", "cost_rub": 0}
        ),
    )

    def process(data):
        c.send("recognize", data)
        run_food_job(factory)
        return c.send("drafts")[0]

    d = process({"text": "Напиток 450 мл"})
    rejected = process({**refs(d)[0], "text": transcript})
    assert rejected["error"] and rejected["items"] == d["items"]
    fixed = process({**refs(rejected)[0], "text": transcript})
    assert not fixed.get("error")
    assert fixed["items"][0]["amount"] == 450
    assert fixed["items"][0]["actual"] == pytest.approx(
        {"kcal": 180, "protein": 1.8, "fat": 0, "carbs": 13.5}
    )
    assert fixed["label_source"]["estimated_fields"] == ["protein"]
    assert fixed["label_source"]["nutrition_source"] == "user"
    total = process({**refs(fixed)[0], "text": "Во всей порции 450 мл 225 ккал."})
    assert not total.get("error")
    assert total["items"][0]["amount"] == 450
    assert total["items"][0]["actual"] == pytest.approx(
        {"kcal": 225, "protein": 1.8, "fat": 0, "carbs": 13.5}
    )
    unclear = process({**refs(total)[0], "text": "Калорий 100."})
    assert unclear["items"] == total["items"]
    assert "Калорийность указана на 100 мл или на всю порцию?" in unclear["error"]
    assert any("оценены: белки" in note for note in unclear["uncertainty"])
    (food,) = unclear["items"]
    food["basis"]["protein"] = 1.5
    c.send("draft_update", {**refs(unclear)[0], "items": [food]})
    (reopened,) = c.send("drafts")
    assert not reopened["label_source"]["estimated_fields"]
    assert not reopened["uncertainty"]
    assert reopened["items"][0]["actual"]["protein"] == 6.75
    assert c.send("diary")["total"]["kcal"] == 0


def test_maintenance_proposal_notification(factory, monkeypatch):
    settings = SETTINGS.model_copy(update={"miniapp_url": "https://example.test"})
    start = datetime(2026, 11, 23, 5, tzinfo=UTC)
    now = start + timedelta(days=7)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, start, create=True)
        profile = ProfileData.model_validate({**PROFILE, "goal": "lose", "goal_weight": 74})
        app.confirm_profile(profile, app.target_plan(profile)[0])
        app.now = now
        for days_ago in (5, 2, 0):
            app.measure(app.day_at(now - timedelta(days=days_ago)), "weight", 73.9)
        queue_due(app)
        key = db.scalar(select(Job.id).where(Job.kind == "proposal"))
        assert key
        owner = app.owner

    sent = []

    class Bot:
        async def send_message(self, chat, text, reply_markup):
            assert chat == OWNER
            sent.append((text, reply_markup.inline_keyboard[0][0]))
            return SimpleNamespace(message_id=1)

    monkeypatch.setattr(worker, "now", lambda: now)
    asyncio.run(worker.run_job(factory, settings, Bot(), key, owner))
    [(text, button)] = sent
    assert "поддержанию веса" in text and "вашего подтверждения" in text
    assert "расхода энергии" not in text
    assert button.text == "Сравнить цели питания"
    assert "?destination=proposal_" in button.web_app.url


def test_mini_notifications(factory, monkeypatch):
    settings = SETTINGS.model_copy(update={"miniapp_url": "https://example.test"})
    start = datetime(2026, 11, 23, 5, tzinfo=UTC)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, start, create=True)
        profile = ProfileData.model_validate(PROFILE)
        target, _ = app.target_plan(profile)
        app.confirm_profile(profile, target)
        app.measure(app.day_at(start), "weight", 75)
        app.apply_settings(
            {
                "schedule": [
                    "weight",
                    {"enabled": True, "hour": 8, "minute": 0, "weekdays": list(range(7))},
                ]
            }
        )
        app.apply_settings(
            {"schedule": ["report", {"period": 7, "weekday": 6, "hour": 19, "minute": 0}]}
        )
        due = next_report(app)
        owner = app.owner

    sent = []

    class Bot:
        async def send_message(self, chat, text, reply_markup):
            assert chat == OWNER
            sent.append((text, reply_markup.inline_keyboard[0][0].web_app.url))
            return SimpleNamespace(message_id=len(sent))

    def schedule(now, configure=None):
        monkeypatch.setattr(worker, "now", lambda: now)
        with factory.begin() as db:
            app = TelegramDiary.open(db, settings, owner, now)
            if configure:
                configure(app)
            queue_due(app)
            queue_due(app)
        for _ in range(10):
            with factory() as db:
                jobs = [
                    (j.id, j.kind)
                    for j in db.scalars(
                        select(Job).where(Job.owner == owner, Job.status == "ready", Job.due <= now)
                    )
                ]
            if not jobs:
                break
            for key, _ in jobs:
                asyncio.run(worker.run_job(factory, settings, Bot(), key, owner))
                asyncio.run(worker.run_job(factory, settings, Bot(), key, owner))

    regular = start + timedelta(days=1)
    schedule(regular)
    assert len(sent) == 1 and sent[0][0] == "Не забудьте записать вес."
    schedule(regular)
    assert len(sent) == 1
    gap = start + timedelta(days=4, hours=4)
    schedule(
        gap,
        lambda app: (
            app.apply_settings(
                {"schedule": ["weight", {"enabled": False, "hour": 8, "minute": 0}]}
            ),
            app.apply_settings({"weight_gap": False}),
        ),
    )
    assert len(sent) == 1
    schedule(gap, lambda app: app.apply_settings({"weight_gap": True}))
    assert len(sent) == 2 and "последние три дня" in sent[-1][0]
    assert "оценку расхода энергии" in sent[-1][0]
    schedule(gap + timedelta(days=1))
    assert len(sent) == 2

    def manual_before_automatic(app):
        app.measure(app.resolve_day("yesterday"), "weight", 75)
        report = request_report(app, 7)
        assert report.data["source"] == "manual"

    schedule(due, manual_before_automatic)
    assert (
        len(sent) == 3
        and "Отчёт за неделю готов" in sent[-1][0]
        and "?destination=report_" in sent[-1][1]
    )
    schedule(due)
    assert len(sent) == 3
    with factory() as db:
        reports = list(db.scalars(select(Record).where(Record.kind == "report")))
        assert len(reports) == 2
        assert {report.data["source"] for report in reports} == {"manual", "automatic"}
        assert len({report.data["end"] for report in reports}) == 1
        report = next(report for report in reports if report.data["source"] == "automatic")
        assert report.data["delivery"] == "delivered"
    schedule(
        due + timedelta(days=7),
        lambda app: (
            app.apply_settings({"schedule": ["report", {"period": 0}]}),
            app.apply_settings({"weight_gap": False}),
        ),
    )
    assert len(sent) == 3


def test_two_optical_codes_in_one_photo_survive_to_separate_previews(factory, monkeypatch):
    import base64
    from io import BytesIO

    import zxingcpp
    from PIL import Image

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)
    products = {
        "4006381333931": Label(name="Сыр", energy=350, protein=25, fat=26, carbs=4),
        "5901234123457": Label(name="Йогурт", energy=80, protein=6, fat=4, carbs=5),
    }
    photo = Image.new("RGB", (1250, 520), "white")
    for n, code in enumerate(products):
        bars = zxingcpp.create_barcode(code, zxingcpp.BarcodeFormat.EAN13)
        photo.paste(
            Image.fromarray(zxingcpp.write_barcode_to_image(bars, scale=4)), (40 + 620 * n, 35)
        )
    buffer = BytesIO()
    photo.save(buffer, "JPEG")
    encoded = base64.b64encode(buffer.getvalue()).decode()
    looked_up = []

    def catalogue(settings, code):
        looked_up.append(code)
        return products[code], "found"

    def provider(settings, category, payload, image=None):
        assert set(payload["known_barcodes"]) == set(products)
        assert {entry["barcode"]: entry["name"] for entry in payload["catalogue"]} == {
            code: product.name for code, product in products.items()
        }
        candidates = [
            {
                "kind": "label",
                "catalogue_ref": label["catalogue_ref"],
                "label": {"name": label["name"], "consumed_amount": 50, "consumed_unit": "g"},
            }
            for label in reversed(payload["catalogue"])
        ]
        return Outcome(
            parse_mini_food({"candidates": candidates, "barcode_only": True}), {"result": "ok"}
        )

    monkeypatch.setattr(mini_recognition, "product_lookup", catalogue)
    monkeypatch.setattr(mini_recognition, "polza", provider)
    client.send("recognize", {"photos": [encoded, encoded], "text": "По 50 г каждого продукта"})
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        owner, key = job.owner, job.id
    kind, attempt = worker.claim(factory, SETTINGS, key, owner)
    assert kind == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key, attempt)
    assert sorted(looked_up) == sorted(products)
    drafts = client.send("drafts")
    assert len(drafts) == 2
    client.send("food_review_save", {"groups": refs(*drafts)})
    entries = [e["data"] for e in client.send("diary")["entries"] if e["kind"] == "food"]
    assert len(entries) == 2
    assert {e["name"]: e["actual"]["kcal"] for e in entries} == {"Сыр": 175, "Йогурт": 40}


@pytest.mark.parametrize("capture", ["text", "screenshot", "caption", "voice"])
def test_recognition_uses_the_selected_day(factory, monkeypatch, capture):
    import base64
    from io import BytesIO

    from PIL import Image
    from test_miniapp_stage2 import FOOD

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    diary = client.enroll()["diary"]
    selected = diary["previous"]["id"]
    explicit = capture != "screenshot"
    destination = diary["next"]
    date_text = f"Запиши на {destination['date']}"
    request = {"day": selected, "text": "Рис 250 г"}
    if capture != "text":
        image = BytesIO()
        Image.new("RGB", (240, 240), "white").save(image, "JPEG")
        request["photos"] = [base64.b64encode(image.getvalue()).decode()]
    if capture in ("text", "caption"):
        request["text"] += f". {date_text}"
    elif capture == "voice":
        monkeypatch.setattr(mini_recognition, "normalize_audio", lambda encoded: encoded)
        monkeypatch.setattr(
            mini_recognition,
            "transcribe",
            lambda *a: Outcome(date_text, {"result": "ok", "cost_rub": 0}),
        )
        request["audio"] = base64.b64encode(b"offline audio").decode()

    def recognize(settings, category, payload, image=None):
        assert "calendar_today" not in payload
        if review := payload.get("review_candidates"):
            assert date_text in payload["text"]
            ref = {"candidate_ref": review[0]["id"]}
        else:
            assert bool(image) == (capture != "text")
            assert (date_text in payload["text"]) == explicit
            ref = {}
        candidate = {
            "kind": "food",
            "foods": [FOOD],
            "day": destination["date"],
            "day_quote": destination["date"],
            **ref,
        }
        return Outcome(
            parse_mini_food({"candidates": [candidate]}), {"result": "ok", "cost_rub": 0}
        )

    monkeypatch.setattr(mini_recognition, "polza", recognize)

    def process(request):
        client.send("recognize", request)
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        kind, attempt = worker.claim(factory, SETTINGS, job.id, job.owner)
        assert kind == "mini_food"
        mini_recognition.run(factory, SETTINGS, job.owner, job.id, attempt)
        (draft,) = client.send("drafts")
        assert not draft.get("error")
        assert draft["day"] == selected
        return draft

    draft = process(request)
    if capture == "text":
        draft = process({**refs(draft)[0], "groups": refs(draft), "text": date_text})
    client.send("food_review_save", {"groups": refs(draft)})
    assert client.send("diary", {"day": selected})["total"]["kcal"] == 320
    assert client.send("diary", {"day": destination["id"]})["total"]["kcal"] == 0
    assert client.send("diary")["total"]["kcal"] == 0


def test_standalone_amount_completes_and_resizes_one_label_without_a_job(factory, monkeypatch):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    label = {
        "name": "Морс",
        "package_volume": 500,
        "basis_amount": 100,
        "basis_unit": "ml",
        "energy": 40,
        "protein": 0,
        "fat": 0,
        "carbs": 10,
        "nutrition_source": "label",
    }
    response = parse_mini_food({"candidates": [{"kind": "label", "label": label}]})
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *a, **k: Outcome(response, {"result": "ok", "cost_rub": 0}),
    )
    client.send("recognize", {"text": "Морс"})
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food"))
    kind, attempt = worker.claim(factory, SETTINGS, job.id, job.owner)
    assert kind == "mini_food"
    mini_recognition.run(factory, SETTINGS, job.owner, job.id, attempt)
    (draft,) = client.send("drafts")
    assert draft["pending"] and draft["question"]
    for text, amount in (("200 мл", 200), ("75,5мл", 75.5)):
        updated = client.send("recognize", {**refs(draft)[0], "groups": refs(draft), "text": text})
        assert updated["id"] == draft["id"] and updated["version"] > draft["version"]
        assert not updated["processing"] and not updated.get("question")
        assert updated["label_source"]["package_volume"] == 500
        assert updated["label_source"]["amount"] == amount
        assert updated["items"][0]["actual"]["kcal"] == pytest.approx(amount * 0.4)
        assert client.send("diary")["total"]["kcal"] == 0
        (draft,) = client.send("drafts")
    with factory() as db:
        assert not db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
    client.send("food_review_save", {"groups": refs(draft)})
    assert client.send("diary")["total"]["kcal"] == pytest.approx(30.2)


def test_single_package_caption_and_followup_do_not_duplicate_food(factory, monkeypatch):
    import base64
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    image = BytesIO()
    Image.new("RGB", (240, 240), "white").save(image, "JPEG")
    label = {
        "name": "Пирог",
        "package_mass": 395,
        "energy": 221,
        "protein": 12,
        "fat": 10,
        "carbs": 21,
    }

    def process(data, candidate):
        monkeypatch.setattr(
            mini_recognition,
            "polza",
            lambda *a, **k: Outcome(
                parse_mini_food({"candidates": [candidate]}), {"result": "ok", "cost_rub": 0}
            ),
        )
        client.send("recognize", data)
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        kind, attempt = worker.claim(factory, SETTINGS, key, owner)
        assert kind == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key, attempt)
        (draft,) = client.send("drafts")
        return draft

    draft = process(
        {"photos": [base64.b64encode(image.getvalue()).decode()], "text": "1/4"},
        {"kind": "label", "label": label},
    )
    (item,) = draft["items"]
    assert item["amount"] == 98.75 and item["actual"]["kcal"] == pytest.approx(218.2375)
    assert not draft.get("question")
    half = client.send("recognize", {**refs(draft)[0], "groups": refs(draft), "text": "1 / 2"})
    assert not half.get("processing") and not half.get("question")
    assert half["items"][0]["amount"] == 49.375
    assert half["label_source"]["package_mass"] == 395
    assert half["label_source"]["packages_consumed"] is None
    assert client.send("diary")["total"]["kcal"] == 0
    changed = process(
        {**refs(half)[0], "groups": refs(half), "text": "1/2 упаковки"},
        {
            "kind": "label",
            "candidate_ref": draft["id"],
            "label": {"name": "Пирог", "packages_consumed": 0.5},
        },
    )
    assert changed["items"][0]["amount"] == 197.5
    client.send("food_review_save", {"groups": refs(changed)})
    (entry,) = [e for e in client.send("diary")["entries"] if e["kind"] == "food"]
    assert entry["data"]["actual"]["kcal"] == pytest.approx(436.475)


def test_fraction_scales_latest_review_and_diary_edit_without_inventing_pieces(
    factory, monkeypatch
):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    food = {
        "name": "Галеты",
        "amount": 108,
        "unit": "g",
        "item_count": 6,
        "basis_amount": 100,
        "basis_unit": "g",
        "basis": {"kcal": 400, "protein": 10, "fat": 12, "carbs": 63},
    }
    draft = client.send("new_food", {"items": [food]})
    data = {**refs(draft)[0], "groups": refs(draft), "text": "1/2"}
    op = uuid4().hex
    half = client.send("recognize", data, op=op)
    assert client.send("recognize", data, op=op) == half
    assert half["items"][0]["item_count"] == 3 and half["items"][0]["amount"] == 54
    client.send("food_review_save", {"groups": refs(half)})
    (entry,) = [e for e in client.send("diary")["entries"] if e["kind"] == "food"]
    edit = client.send("entry_edit", refs(entry)[0])
    edited = {**edit["items"][0], "amount": 52}
    result = client.send("recognize", {**refs(edit)[0], "review_items": [edited], "text": "1/2"})
    assert result["items"][0]["amount"] == 26 and result["items"][0]["item_count"] is None
    assert client.send("diary")["total"]["kcal"] == 216
    client.send("confirm_food", {**refs(result)[0], "items": result["items"]})
    assert client.send("diary")["total"]["kcal"] == 104
