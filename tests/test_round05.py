"""Round 05 contracts through real draft and notification workflows."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_miniapp_stage2 import OWNER, PROFILE, SETTINGS, Client, refs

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
    c.send("recognize", {"text": "Тестовый продукт"})
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        owner, key = job.owner, job.id
    assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key)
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
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)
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

    def run():
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)
        return key

    key = run()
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
    if scenario in ("cancel", "cancel_during_delay"):
        assert not c.send("drafts")
        return
    (review,) = c.send("drafts")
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
        run()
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
    assert image_data(raw)[1] == (code if decoded else None)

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
            else [code]
        )
        if payload["catalogue"]:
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
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        owner, key = job.owner, job.id
    assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key)
    rows = c.send("drafts")
    assert len(rows) == 1 and not rows[0]["processing"]
    draft = rows[0]
    assert looked_up == ([] if scenario in ("invalid_digits", "unreadable") else [code])
    assert len(calls) == (2 if found and not decoded else 1)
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
def test_portion_estimate_uses_existing_card_warning(factory, monkeypatch, estimated):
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
            uncertainty_note="Размер порции неизвестен. Принята чашка 250 мл.",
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
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        owner, key = job.owner, job.id
    assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key)
    rows = c.send("drafts")
    assert len(rows) == 1 and not rows[0].get("error") and not rows[0].get("question")
    draft = rows[0]
    assert len(draft["items"]) == 1
    assert draft["items"][0]["amount"] == food["amount"]
    assert draft["items"][0]["actual"]["kcal"] == pytest.approx(food["amount"] * 0.155)
    if estimated:
        assert draft["uncertainty"] == [
            "Недостаточно данных для точной оценки пищевой ценности. Размер порции неизвестен. Принята чашка 250 мл."
        ]
    else:
        assert not draft["uncertainty"]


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
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)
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
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert worker.claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)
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
