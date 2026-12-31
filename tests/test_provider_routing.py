"""Recognition routing uses only synthetic payloads and in-memory transports."""

import base64
import json
from collections import Counter
from datetime import UTC, datetime
from io import BytesIO
from random import Random

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from test_miniapp_stage2 import FOOD, SETTINGS, Client, refs, run_food_job

from nutrium import mini_recognition, providers, worker
from nutrium.config import Settings
from nutrium.integrations import Outcome, chat_completion
from nutrium.ops import metrics
from nutrium.providers import ChatRoute, RouteCircuit, Tariff, route_order
from nutrium.recognition import parse_mini_food
from nutrium.storage import Job, ModelCost, Record


def config(**kwargs):
    return Settings(
        _env_file=None,
        polza_key="fixture-polza",
        nodul_key="fixture-nodul",
        routerai_key="fixture-routerai",
        nodul_history_verified=True,
        routerai_history_verified=True,
        **kwargs,
    )


def test_configuration_and_weights(monkeypatch):
    s = config()
    routes = s.recognition_routes
    assert [r.name for r in routes] == ["polza", "nodul", "routerai"]
    assert s.model_copy(update={"nodul_history_verified": False}).recognition_routes == [
        routes[0],
        routes[2],
    ]
    assert [
        r.name for r in s.model_copy(update={"polza_recognition_weight": 0}).recognition_routes
    ] == ["nodul", "routerai"]
    assert s.model_copy(update={"polza_key": SecretStr("")}).recognition_available
    assert not s.model_copy(update={"polza_key": SecretStr("")}).voice_available
    assert not Settings(_env_file=None).recognition_available
    assert (
        s.model_copy(
            update={
                "additional_recognition_routes": [
                    ChatRoute(
                        name="new",
                        url="https://example.test/api/chat/completions",
                        key="fixture",
                        history_verified=True,
                    )
                ]
            }
        )
        .recognition_routes[-1]
        .name
        == "new"
    )
    with pytest.raises(RuntimeError, match="unique"):
        _ = s.model_copy(update={"additional_recognition_routes": [routes[0]]}).recognition_routes
    monkeypatch.setattr(providers, "choices", Random(18).choices)
    counts = Counter()
    for _ in range(6000):
        order = route_order(routes)
        assert len({r.name for r in order}) == 3
        counts[order[0].name] += 1
    assert all(1850 < counts[r.name] < 2150 for r in routes)
    weighted = [routes[0].model_copy(update={"weight": 9}), routes[1]]
    assert 0.88 < sum(route_order(weighted)[0].name == "polza" for _ in range(6000)) / 6000 < 0.92


def test_text_priority_preserves_other_positions_and_photo_weights(monkeypatch):
    polza, nodul, routerai = config().recognition_routes
    monkeypatch.setattr(providers, "choices", lambda remaining, **kwargs: remaining[:1])
    routes = [routerai, polza, nodul]
    assert route_order(routes, text_only=True) == [nodul, polza, routerai]
    assert route_order(routes, text_only=False) == routes
    assert route_order([routerai, polza], text_only=True) == [routerai, polza]
    assert route_order([polza, nodul], text_only=True) == [polza, nodul]


def test_reused_photos_keep_the_weighted_route_on_correction(factory, monkeypatch):
    settings = config()
    for name in (
        "nodul_key",
        "routerai_key",
        "nodul_history_verified",
        "routerai_history_verified",
    ):
        monkeypatch.setattr(SETTINGS, name, getattr(settings, name))
    monkeypatch.setattr(providers, "choices", lambda remaining, **kwargs: remaining[-1:])
    monkeypatch.setattr(mini_recognition, "ROUTE_CIRCUIT", RouteCircuit())
    calls = []

    def respond(route, category, payload, image):
        assert route.model == providers.PHOTO_MODEL
        calls.append((route.name, image))
        food = {**FOOD, "amount": 125 if payload.get("previous") else 250}
        return Outcome(
            parse_mini_food({"candidates": [{"kind": "food", "foods": [food]}]}),
            {"result": "ok", "cost_rub": 0},
        )

    monkeypatch.setattr(mini_recognition, "chat_completion", respond)
    client = Client(factory)
    client.enroll()

    def recognize(data):
        assert client.send("recognize", data)["processing"]
        key, owner = worker.candidate(factory, delivery=False)
        kind, attempt = worker.claim(factory, SETTINGS, key, owner)
        assert kind == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key, attempt)
        return client.send("drafts")[0]

    image = BytesIO()
    Image.new("RGB", (240, 240), "white").save(image, "JPEG")
    draft = recognize({"photos": [base64.b64encode(image.getvalue()).decode()]})
    changed = recognize({**refs(draft)[0], "text": "Я съел только 125 г"})
    assert changed["items"][0]["amount"] == 125
    assert calls[0][0] == "routerai" and calls[0][1]
    assert calls[1] == calls[0]


def test_circuit_recovery_and_stale_inflight_results():
    time = [0.0]
    circuit = RouteCircuit(lambda: time[0])
    route = config().recognition_routes[0]
    old = circuit.acquire(route)
    circuit.finish(circuit.acquire(route), False)
    circuit.finish(circuit.acquire(route), False)
    assert circuit.acquire(route) is None
    circuit.finish(old, True)
    assert circuit.acquire(route) is None
    time[0] = 60
    trial = circuit.acquire(route)
    assert trial.probe and circuit.acquire(route) is None
    circuit.finish(trial, False)
    time[0] = 179
    assert circuit.acquire(route) is None
    time[0] = 180
    trial = circuit.acquire(route)
    circuit.finish(trial, None)
    assert circuit.acquire(route) is None
    time[0] = 300
    trial = circuit.acquire(route)
    circuit.finish(trial, True)
    assert not circuit.acquire(route).probe
    # Recovery resets the threshold and initial backoff.
    circuit.finish(circuit.acquire(route), False)
    assert circuit.acquire(route) is not None


@pytest.mark.parametrize(
    "provider,cost,unit,expected",
    [
        ("polza", {"cost_rub": 0.12}, "rub", 0.12),
        ("nodul", {"cost": 0.003}, "pnp", 0.3),
        ("routerai", {"cost": 0.44}, "rub", 0.44),
    ],
)
@pytest.mark.parametrize("photo", [True, False])
def test_transport_preserves_prompt_and_billing(provider, cost, unit, expected, photo):
    route = next(r for r in config().recognition_routes if r.name == provider).model_copy(
        update={
            "tariff": Tariff(
                input_rub_per_million=10, output_rub_per_million=50, cached_rub_per_million=2
            )
        }
    )

    if photo:
        route = route.for_photos()
    prefix = "global-1/" if provider == "nodul" else ""
    assert route.model == prefix + (providers.PHOTO_MODEL if photo else providers.MODEL)
    assert route.model_copy(update={"name": "custom"}).for_photos().model == route.model

    def respond(request):
        body = json.loads(request.content)
        assert str(request.url) == route.url
        assert request.headers["Authorization"] == "Bearer " + route.key.get_secret_value()
        assert body["model"] == route.model
        assert body["response_format"] == {"type": "json_object"}
        assert body["max_tokens" if photo else "max_completion_tokens"] == 6144
        assert body.get("provider") == ({"zdr": True} if provider == "nodul" else None)
        if photo:
            assert body["messages"][1]["content"][1]["image_url"]["url"].startswith(
                "data:image/jpeg;"
            )
        return httpx.Response(
            200,
            json={
                "id": "test-gen-123",
                "model": route.model,
                "provider": "upstream-test",
                "usage": {
                    "prompt_tokens": 6000,
                    "completion_tokens": 500,
                    "prompt_tokens_details": {"cached_tokens": 1000},
                    "completion_tokens_details": {"reasoning_tokens": 100},
                    **cost,
                },
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"candidates": [{"kind": "food", "foods": [FOOD]}]}
                            )
                        }
                    }
                ],
            },
            headers={"X-Request-Id": "test-request-123"},
        )

    result = chat_completion(
        route,
        "mini_food",
        {"text": "Тест"},
        [b"synthetic-image"] if photo else None,
        transport=httpx.MockTransport(respond),
    )
    assert result.value
    assert result.metrics["cost_rub"] == pytest.approx(expected)
    assert result.metrics["cost_unit"] == unit
    assert result.metrics["cost_amount"] == next(iter(cost.values()))
    assert result.metrics["cost_source"] == "reported"
    if photo:
        assert result.metrics.get("estimated_cost_rub") is None
    else:
        assert result.metrics["estimated_cost_rub"] == pytest.approx(0.077)
    assert result.metrics["generation_id"] == "test-gen-123"
    assert result.metrics["actual_model"] == route.model
    assert result.metrics["upstream_provider"] == "upstream-test"
    assert result.metrics["cached_tokens"] == 1000
    assert result.metrics["reasoning_tokens"] == 100
    assert "fixture-" not in str(result.metrics)


def test_missing_cost_is_not_zero_and_billed_invalid_response_is_recorded():
    route = config().recognition_routes[1]
    result = chat_completion(
        route,
        "mini_food",
        {"text": "Тест"},
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"usage": {"cost": 0.001}, "choices": ["broken"]},
            )
        ),
    )
    assert not result.value and result.metrics["failure_reason"] == "invalid_response"
    assert result.metrics["cost_rub"] == pytest.approx(0.1)
    result = chat_completion(
        route,
        "mini_food",
        {"text": "Тест"},
        transport=httpx.MockTransport(
            lambda req: httpx.Response(503, json={"error": "unavailable"})
        ),
    )
    assert result.retry and result.metrics["cost_rub"] is None
    assert result.metrics["cost_source"] == "unknown"


@pytest.mark.parametrize(
    "scenario", ["success", "all_fail", "quota", "cancel", "bad_request", "clear", "delete"]
)
def test_worker_failover_keeps_quota_and_draft(factory, monkeypatch, scenario):
    for name in ("polza_key", "nodul_key", "routerai_key"):
        monkeypatch.setattr(SETTINGS, name, SecretStr("fixture-" + name))
    for name in ("nodul_history_verified", "routerai_history_verified"):
        monkeypatch.setattr(SETTINGS, name, True)
    if scenario == "quota":
        monkeypatch.setattr(SETTINGS, "provider_calls_per_account", 1)
    # Draw RouterAI before Nodul so the worker must apply the text preference.
    order = ["polza", "routerai", "nodul"]
    monkeypatch.setattr(
        providers, "choices", lambda routes, **kw: [min(routes, key=lambda r: order.index(r.name))]
    )
    monkeypatch.setattr(mini_recognition, "ROUTE_CIRCUIT", RouteCircuit())
    monkeypatch.setattr(mini_recognition, "sleep", lambda _: pytest.fail("No same-route delay"))
    client = Client(factory)
    assert client.enroll()["recognition"]
    draft = client.send("recognize", {"text": "Тестовое блюдо 250 г"})
    calls = []

    def respond(route, category, payload, image):
        calls.append((route.name, payload))
        if scenario == "cancel":
            client.send("draft_cancel", refs(draft)[0])
        if scenario in ("clear", "delete"):
            client.send("clear" if scenario == "clear" else "delete_account", {"confirm": True})
            response = httpx.Response(
                200,
                json={
                    "usage": {"cost_rub": 0.25},
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"candidates": [{"kind": "food", "foods": [FOOD]}]}
                                )
                            }
                        }
                    ],
                },
            )
        elif route.name == "polza":
            response = httpx.Response(400 if scenario == "bad_request" else 503, json={})
        elif route.name == "nodul":
            response = httpx.Response(
                200,
                json={
                    "usage": {"cost": 0.002},
                    "choices": [{"message": {"content": "not json"}}],
                },
            )
        elif scenario == "all_fail":
            response = httpx.Response(402, json={})
        else:
            response = httpx.Response(
                200,
                json={
                    "usage": {"cost": 0.25},
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"candidates": [{"kind": "food", "foods": [FOOD]}]}
                                )
                            }
                        }
                    ],
                },
            )
        return chat_completion(
            route, category, payload, image, transport=httpx.MockTransport(lambda _: response)
        )

    monkeypatch.setattr(mini_recognition, "chat_completion", respond)
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda settings, category, payload, image=None: respond(
            settings.recognition_routes[0], category, payload, image
        ),
    )
    owner, key = run_food_job(factory)
    expected = ["polza", "nodul", "routerai"] if scenario in ("success", "all_fail") else ["polza"]
    assert [name for name, _ in calls] == expected
    assert all(payload == calls[0][1] for _, payload in calls)
    with factory() as db:
        rows = list(
            db.scalars(select(ModelCost).where(ModelCost.task == key).order_by(ModelCost.attempt))
        )
        assert [row.data["provider"] for row in rows] == expected
        assert [row.data["attempt_role"] for row in rows] == ["primary"] + ["fallback"] * (
            len(rows) - 1
        )
        assert all(row.data["result"] != "started" for row in rows)
        quota = list(db.scalars(select(Record).where(Record.kind == "quota")))
        if scenario in ("clear", "delete"):
            from nutrium.storage import Account, Draft

            assert db.get(Job, key) is None
            assert not db.scalars(select(Draft).where(Draft.owner == owner)).all()
            assert not db.scalars(select(Record).where(Record.kind == "mini_source")).all()
            assert rows[0].data["cost_rub"] == pytest.approx(0.25)
            if scenario == "delete":
                assert db.get(Account, owner) is None
                assert rows[0].owner is None
                assert not quota
            else:
                assert db.get(Account, owner) is not None
                assert rows[0].owner == owner
                assert len(quota) == 1 and quota[0].data["state"] == "released"
        if scenario == "delete":
            return
        assert len(quota) == 1
        if scenario != "success":
            assert quota[0].data["state"] == "released"
    assert client.send("diary")["total"]["kcal"] == 0
    if scenario in ("cancel", "clear"):
        assert not client.send("drafts")
    else:
        (review,) = client.send("drafts")
        assert not review["processing"]
        if scenario == "success":
            assert review["items"] and not review.get("error")
            summary = metrics(factory, datetime.now(UTC))["recognition_providers_7d"]
            assert summary["polza"]["primary"]["unknown_cost_calls"] == 1
            assert summary["nodul"]["fallback"]["reported_cost_rub"] == pytest.approx(0.2)
            assert summary["routerai"]["fallback"]["reported_cost_rub"] == pytest.approx(0.25)
        else:
            assert review["error"] and review["retry_available"]


def test_unverified_routes_not_enabled():
    s = Settings(_env_file=None, polza_key="", nodul_key="fixture", routerai_key="fixture")
    assert not s.recognition_available


@pytest.mark.parametrize(
    "case",
    [
        "initial",
        "portion",
        "manual",
        "partial",
        "package",
        "name",
        "basis",
        "estimate",
        "wrong_target",
    ],
)
def test_explicit_reread_replaces_only_matching_model_nutrition(factory, monkeypatch, case):
    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("synthetic"))
    client = Client(factory)
    client.enroll()
    label = {
        "name": "Мюсли",
        "energy": 330,
        "protein": 10,
        "fat": 6,
        "carbs": 60,
        "nutrition_source": "label",
        "basis_amount": 100,
        "basis_unit": "g",
        "package_mass": 450,
        "consumed_amount": 60,
        "consumed_unit": "g",
    }

    def reply(settings, category, payload, image=None):
        assert image
        if not payload.get("review_candidates"):
            result = [
                {
                    "kind": "label",
                    "label": label,
                    "estimated": True,
                    "uncertainty": "photo_portion",
                },
                {"kind": "food", "foods": [FOOD]},
            ]
        else:
            assert not payload.get("source_text") and not payload.get("previous")
            assert payload["review_candidates"] == [
                {"id": target["id"], "candidate_name": "Мюсли"},
                {"id": sibling["id"], "candidate_name": FOOD["name"]},
            ]
            change = {
                "partial": {"carbs": None},
                "package": {"package_mass": 300},
                "name": {"name": "Гранола"},
                "basis": {"basis_unit": "ml"},
                "estimate": {"nutrition_source": "estimate"},
            }.get(case, {})
            result = [
                {
                    "kind": "label",
                    "candidate_ref": target["id"],
                    "label": {**label, "energy": 360, "consumed_amount": 400, **change},
                }
            ]
        return Outcome(parse_mini_food({"candidates": result}), {"result": "ok", "cost_rub": 0})

    monkeypatch.setattr(mini_recognition, "polza", reply)

    def recognize(data):
        assert client.send("recognize", data)["processing"]
        key, owner = worker.candidate(factory, delivery=False)
        kind, attempt = worker.claim(factory, SETTINGS, key, owner)
        assert kind == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key, attempt)
        return sorted(client.send("drafts"), key=lambda d: d["items"][0]["name"])

    buf = BytesIO()
    Image.new("RGB", (240, 240), "white").save(buf, "JPEG")
    target, sibling = recognize({"photos": [base64.b64encode(buf.getvalue()).decode()]})
    if case in ("manual", "portion"):
        item = target["items"][0]
        edit = {"amount": 80} if case == "portion" else {"basis": {**item["basis"], "kcal": 310}}
        target = client.send("draft_update", {**refs(target)[0], "items": [{**item, **edit}]})
    result, other = recognize(
        {
            **refs(target)[0],
            "groups": refs(target, sibling),
            "text": "Перепроверь КБЖУ тестового блюда по этикетке"
            if case == "wrong_target"
            else "Перепроверь КБЖУ мюсли по этикетке на фото",
        }
    )
    assert other["items"] == sibling["items"]
    if case not in ("initial", "portion"):
        assert result["error"] and result["items"] == target["items"]
        return
    assert result["items"][0]["basis"]["kcal"] == 360
    assert result["portion_estimated"] is (case == "initial")
    amount = 80 if case == "portion" else 60
    assert result["items"][0]["amount"] == amount
    client.send("food_review_save", {"groups": refs(result, other)})
    assert client.send("diary")["total"]["kcal"] == pytest.approx(320 + 3.6 * amount)
