from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from test_workflows import FOOD, NOW, OWNER, PILOT, PROFILE, enroll

from nutrium.application import Diary
from nutrium.config import Settings
from nutrium.controller import handle_event
from nutrium.inputs import explicit_weight, manual_food, parse_clock, questionnaire_input
from nutrium.integrations import Outcome, polza
from nutrium.presentation import TelegramDiary
from nutrium.recognition import (
    FoodCandidate,
    FoodRecognition,
    Label,
    merge_label,
    update_food_drafts,
)
from nutrium.storage import Job
from nutrium.worker import claim, finish_recognition, prepare_recognition


def test_recognition_batches_multiple_foods_and_keeps_explicit_dates(factory):
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW, create=True)
        target, _ = app.target_plan(PROFILE)
        app.confirm_profile(PROFILE, target)
        current = app.day_at(NOW)
        previous = app.resolve_day("yesterday")
        route = FoodRecognition(
            candidates=[
                FoodCandidate(kind="food", foods=[FOOD], day=previous.label),
                FoodCandidate(kind="food", foods=[FOOD.change(amount=45)], day=previous.label),
                FoodCandidate(kind="food", foods=[FOOD.change(name="Омлет")], estimated=True),
            ]
        )
        outcome = update_food_drafts(
            app,
            route,
            text="Яблоки вчера, а сейчас омлет.",
            default_day=current.id,
            calendar_today=app.today.isoformat(),
        )
        history, today = outcome.drafts
        assert len(history.data["items"]) == 2
        assert history.data["day"] == previous.id
        assert today.data["day"] == current.id
        assert today.data["estimated"]
        app.confirm(today.id, today.version)
        app.confirm(history.id, history.version)
        assert len(app.entries(previous)) == 2
        assert len(app.entries(current)) == 1


def test_late_recognition_keeps_frozen_preview_without_switching_screen(factory, monkeypatch):
    settings = Settings(allowlist=str(OWNER), polza_key="synthetic")
    before = datetime(2026, 11, 26, 0, 59, tzinfo=UTC)
    after = before + timedelta(minutes=2)
    enroll(factory, settings, now=before)
    monkeypatch.setattr("nutrium.worker.now", lambda: after)
    assert handle_event(factory, settings, OWNER, "meal", before, raw="Съел яблоко") == "ok"
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, after)
        key = db.scalar(select(Job.id).where(Job.key == "meal"))
        old_day = app.day_at(before).id
        app.show("settings")
    assert claim(factory, settings, key, OWNER) == "recognize"
    assert prepare_recognition(factory, settings, OWNER, key, reserve=True)
    finish_recognition(
        factory,
        settings,
        OWNER,
        key,
        Outcome(
            FoodRecognition(candidates=[FoodCandidate(kind="food", foods=[FOOD], estimated=True)]),
            {"result": "ok"},
        ),
        None,
        1,
    )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, after)
        assert app.presentation.screen["name"] == "settings"
        (draft,) = app.open_drafts()
        assert draft.data["day"] == old_day
        assert app.confirm(draft.id, draft.version)["day"] == old_day


def test_weight_parser_distinguishes_body_and_food():
    assert explicit_weight("Торт, вес 250 г") is None
    assert explicit_weight("Вес 250 граммов") is None
    assert explicit_weight("Вес 76,2") == (76.2, None, "")


def test_label_merge_requires_identity_basis_and_consistent_values():
    yogurt = Label(name="Йогурт A", energy=80, protein=6).pending()
    assert merge_label(Label(name="Йогурт B", fat=1), yogurt)["nutrition"]["protein"] is None
    assert (
        merge_label(Label(name="Йогурт A", energy=99, fat=1), yogurt)["nutrition"]["protein"]
        is None
    )
    assert (
        merge_label(Label(name="Йогурт A", basis_unit="ml", fat=1), yogurt)["nutrition"]["protein"]
        is None
    )
    assert merge_label(Label(name="Йогурт A", fat=1), yogurt)["nutrition"]["protein"] == 6
    yogurt["nutrition"] = dict(sorted(yogurt["nutrition"].items()))
    updated = merge_label(Label(name="Йогурт A", energy=80, fat=1), yogurt)
    assert updated["nutrition"] == {"kcal": 80, "protein": 6, "fat": 1, "carbs": None}


def test_manual_food_on_home_and_ambiguity_free_local_schedule(factory):
    enroll(factory)
    item = manual_food("Кефир 150 мл, на 100 мл 50 ккал, белки 3, жиры 2, углеводы 5")
    assert item.actual().kcal == 75
    assert parse_clock("в восемь вечера") == (20, 0)
    assert (
        handle_event(
            factory,
            PILOT,
            OWNER,
            "schedule",
            NOW,
            raw="Присылай отчёт по воскресеньям в восемь вечера",
        )
        == "ok"
    )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert app.account.settings["report"]["weekday"] == 6
        assert app.account.settings["report"]["hour"] == 20
        assert not app.open_drafts()
    assert (
        handle_event(
            factory,
            PILOT,
            OWNER,
            "food",
            NOW,
            raw="Банан 120 г, 110 ккал, белки 1, жиры 0, углеводы 25",
        )
        == "ok"
    )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, PILOT, OWNER, NOW)
        assert len(app.open_drafts()) == 1
        assert not app.entries(app.day_at(NOW))


def test_model_rejects_truncated_response_even_when_partial_json_is_valid():
    def respond(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": '{"candidates":[{"kind":"food","foods":[]}]}'},
                    }
                ]
            },
        )

    result = polza(
        Settings(polza_key="synthetic"),
        "food",
        {"text": "яблоко"},
        transport=httpx.MockTransport(respond),
    )
    assert result.value is None
    assert result.metrics["result"] == "incomplete"
    assert not result.retry


def test_combined_questionnaire_fields_are_not_lost():
    data = questionnaire_input("Мне 20, рост 187, вес 76", "birth", NOW.date())
    assert data == {
        "birth": None,
        "age_years": 20,
        "age_as_of": NOW.date().isoformat(),
        "height": 187,
        "weight": 76,
    }


def test_repeat_with_yesterday_uses_today_as_destination(factory):
    settings = Settings(allowlist=str(OWNER), polza_key="synthetic")
    enroll(factory, settings)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        day = app.resolve_day("yesterday")
        earlier = app.new_food([FOOD], day=day.id)
        app.confirm(earlier.id, earlier.version)
    assert (
        handle_event(
            factory,
            settings,
            OWNER,
            "repeat",
            NOW,
            raw="Повтори такое же яблоко, как вчера, но 120 г",
        )
        == "ok"
    )
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, OWNER, NOW)
        (draft,) = app.open_drafts()
        assert draft.data["day"] == app.day_at(NOW).id
        assert draft.data["items"][0]["actual"] == FOOD.change(amount=120).actual().model_dump()
        assert not db.scalar(select(Job).where(Job.kind == "recognize"))


def test_explicit_russian_date_and_locative_city():
    from nutrium.inputs import date_value, parse_zone

    assert date_value("24 ноября", NOW.date()) == "2026-11-24"
    assert date_value("31 декабря", NOW.date()) == "2025-12-31"
    assert parse_zone("Новосибирске") == "Asia/Novosibirsk"


def test_core_import_does_not_load_telegram():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import nutrium.application, nutrium.recognition, nutrium.analytics, "
                "nutrium.scheduling; assert 'aiogram' not in sys.modules; "
                "assert 'nutrium.presentation' not in sys.modules"
            ),
        ],
        check=True,
    )
