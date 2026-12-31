from datetime import timedelta

import httpx
import pytest
from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.config import Settings
from nutrium.domain import RuleError
from nutrium.integrations import product_lookup
from nutrium.recognition import Label
from nutrium.telegram_identity import TelegramDiary

EAN = "4670025410090"
WHEY = Label(name="Сывороточный протеин", energy=430, protein=80, fat=9, carbs=7, serving_mass=30)


def test_barcode_pause_overrides_catalogue_config():
    assert product_lookup(
        Settings(catalog_enabled=True),
        EAN,
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected catalogue request")),
    ) == (None, "disabled")


@pytest.mark.parametrize(
    ("code", "body", "status"),
    [
        (404, {}, "missing"),
        (200, {"status": 0, "status_verbose": "product not found"}, "missing"),
        (429, {}, "unavailable"),
        (503, {}, "unavailable"),
        (200, {"status": 1, "product": []}, "invalid"),
        (200, {"status": 1, "product": {"nutriments": {"fat_100g": -2}}}, "invalid"),
        (200, {"status": 1, "product": {"nutriments": {}}}, "incomplete"),
    ],
)
def test_catalog_response_classes(code, body, status, monkeypatch):
    monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)
    config = PILOT.model_copy(update={"catalog_enabled": True})
    assert product_lookup(
        config, EAN, transport=httpx.MockTransport(lambda _: httpx.Response(code, json=body))
    ) == (None, status)


def test_catalog_selects_one_complete_basis_even_when_preferred_column_is_partial(monkeypatch):
    monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)
    config = PILOT.model_copy(update={"catalog_enabled": True})
    body = {
        "status": 1,
        "product": {
            "name": "fixture",
            "nutrition_data_per": "serving",
            "serving_quantity": 30,
            "serving_quantity_unit": "g",
            "nutriments": {
                "energy-kcal_serving": 129,
                "proteins_serving": 24,
                "energy-kcal_100g": 430,
                "proteins_100g": 80,
                "fat_100g": 9,
                "carbohydrates_100g": 7,
            },
        },
    }

    def get(_):
        return httpx.Response(200, json=body)

    label, status = product_lookup(config, EAN, transport=httpx.MockTransport(get))
    assert status == "found"
    assert label.basis_amount == 100 and label.basis_unit == "g"
    assert label.pending()["nutrition"] == WHEY.pending()["nutrition"]
    body["product"]["nutriments"].update({"fat_serving": 2.7, "carbohydrates_serving": 2.1})
    label, status = product_lookup(config, EAN, transport=httpx.MockTransport(get))
    assert status == "found"
    assert label.basis_unit == "serving" and label.serving_mass == 30
    assert label.pending()["nutrition"] == {"kcal": 129, "protein": 24, "fat": 2.7, "carbs": 2.1}


def test_canceling_one_food_preview_does_not_release_shared_reservation(factory):
    enroll(factory)
    with factory.begin() as db:
        app = TelegramDiary.open(db, PILOT, OWNER, NOW)
        app.reserve_food("one-attempt")
        first = app.new_food([FOOD], reservation="one-attempt")
        second = app.new_food([FOOD], day="yesterday", reservation="one-attempt")
        app.cancel(first)
        assert app.record("quota", "one-attempt").data["state"] == "reserved"
        app.confirm(second.id, second.version)
        assert app.record("quota", "one-attempt").data["state"] == "charged"


def test_rolling_quota_boundary_and_released_slot(factory):
    config = PILOT.model_copy(update={"food_quota": 1})
    enroll(factory, config)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, config, OWNER, NOW)
        reservation = app.reserve_food("charged")
        app.finish_reservation("charged", "charged")
        assert app.reserve_food("charged").id == reservation.id
        app.now = NOW + timedelta(hours=6, seconds=-1)
        with pytest.raises(RuleError, match="в 21:00 по местному времени"):
            app.reserve_food("early")
        app.now += timedelta(seconds=1)
        app.reserve_food("exact")
        app.finish_reservation("exact", "released")
        assert app.reserve_food("retry").data["state"] == "reserved"


def test_catalog_preserves_missing_values(monkeypatch):
    monkeypatch.setattr("nutrium.integrations.BARCODES_ENABLED", True)

    def respond(request):
        assert request.url.path.endswith("/4006381333931.json")
        return httpx.Response(
            200,
            json={
                "product": {
                    "product_name_ru": "Йогурт",
                    "nutriments": {
                        "energy-kcal_100g": 250,
                        "proteins_100g": 10,
                        "carbohydrates_100g": 20,
                    },
                }
            },
        )

    label, status = product_lookup(
        Settings(catalog_enabled=True), "4006381333931", transport=httpx.MockTransport(respond)
    )
    assert status == "incomplete"
    assert label.pending()["nutrition"] == {"kcal": 250, "protein": 10, "fat": None, "carbs": 20}
