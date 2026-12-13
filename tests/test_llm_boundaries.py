import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select
from test_workflows import FOOD, NOW, OWNER, PROFILE

from nutrium.config import Settings
from nutrium.controller import handle_event
from nutrium.integrations import Outcome, polza, transcribe
from nutrium.presentation import TelegramDiary as Diary
from nutrium.storage import Draft, Job, ModelCost
from nutrium.worker import run_job


def real_settings(pilot, tmp_path, **kwargs):
    journal = tmp_path / "deletions.jsonl"
    journal.touch(exist_ok=True)
    return Settings(
        _env_file=None,
        pilot=pilot,
        synthetic=False,
        allowlist=f"{OWNER},{OWNER + 1},{OWNER + 2}" if pilot else "",
        beta_tools=pilot,
        telegram_token="unused-real-mode-token",
        polza_key="mock-provider",
        deletion_secret="fixture-secret-for-real-mode-validation",
        deletion_journal=str(journal),
        polza_history_verified=True,
        **kwargs,
    )


def enroll_real(factory, config, chat=OWNER):
    with factory.begin() as db:
        app = Diary.for_chat(db, config, chat, NOW, create=True)
        app.confirm_profile(PROFILE, app.target_plan(PROFILE)[0])
        app.show("today")
        app.presentation.message_id = 100
        return app.owner


def click(factory, config, key, action, at=NOW):
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, at)
        if action == "confirm":
            draft = app.owned(Draft, app.presentation.screen["id"])
            action = f"ok:{draft.version}"
        revision = app.presentation.revision
    return handle_event(
        factory, config, OWNER, key, at, callback_data=f"{revision}~{action}", message_id=100
    )


def run_recognition(factory, config, key):
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "recognize", Job.key == key))
        assert job is not None
    asyncio.run(run_job(factory, config, object(), job.id, job.owner))


@pytest.mark.parametrize("download_outcome", ["failed", "canceled", "invalid", "completed"])
def test_voice_attempt_is_reserved_only_for_current_download(
    factory, tmp_path, monkeypatch, download_outcome
):
    config = real_settings(True, tmp_path, provider_calls_per_account=1)
    owner = enroll_real(factory, config)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    attempts = []

    class Bot:
        async def download(self, file_id, *, destination, timeout):
            if download_outcome == "failed":
                raise TimeoutError
            if download_outcome == "canceled":
                assert (
                    handle_event(factory, config, OWNER, "cancel-voice", NOW, raw="/cancel") == "ok"
                )
            destination.write(b"bad fixture" if download_outcome == "invalid" else b"OggSfixture")

    def provider(settings, audio):
        with factory() as db:
            assert db.scalar(select(ModelCost)).data["result"] == "started"
        if download_outcome == "invalid":
            return transcribe(settings, audio, transport=httpx.MockTransport(unexpected_request))
        attempts.append(audio)
        return Outcome(None, {"category": "voice", "result": "failed", "cost_rub": None})

    def unexpected_request(_request):
        pytest.fail("Invalid voice attachment reached Polza")

    monkeypatch.setattr("nutrium.worker.transcribe", provider)
    assert (
        handle_event(
            factory,
            config,
            OWNER,
            "voice",
            NOW,
            voice={"file": "sample", "duration": 8, "size": 11},
        )
        == "ok"
    )
    with factory() as db:
        key = db.scalar(select(Job.id).where(Job.kind == "voice"))
    asyncio.run(run_job(factory, config, Bot(), key, owner))
    asyncio.run(run_job(factory, config, Bot(), key, owner))
    with factory() as db:
        rows = db.scalars(select(ModelCost)).all()
        if download_outcome == "completed":
            assert [row.data["result"] for row in rows] == ["failed"]
            assert attempts == [b"OggSfixture"]
        else:
            assert rows == attempts == []


def http_model(monkeypatch, response_candidates):
    calls = []

    def respond(request):
        body = json.loads(request.content)
        calls.append(json.loads(body["messages"][1]["content"][0]["text"]))
        content = json.dumps({"candidates": response_candidates}, ensure_ascii=False)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    def request(settings, category, payload, images):
        assert category == "food"
        return polza(settings, category, payload, images, transport=httpx.MockTransport(respond))

    monkeypatch.setattr("nutrium.worker.polza", request)
    return calls


def test_deterministic_forms_never_create_model_jobs(factory, tmp_path):
    config = real_settings(False, tmp_path)
    enroll_real(factory, config)
    assert click(factory, config, "settings", "settings") == "ok"
    assert handle_event(factory, config, OWNER, "settings-photo", NOW, photo="label") == "error"
    assert (
        handle_event(
            factory,
            config,
            OWNER,
            "settings-voice",
            NOW,
            voice={"file": "voice", "duration": 5, "size": 100},
        )
        == "error"
    )
    assert click(factory, config, "weight", "form:weight") == "ok"
    assert handle_event(factory, config, OWNER, "body-weight", NOW, raw="76,2 кг") == "ok"
    assert click(factory, config, "settings-again", "settings") == "ok"
    assert click(factory, config, "target-form", "form:pins") == "ok"
    assert (
        handle_event(factory, config, OWNER, "pins", NOW, raw="ккал=2200; белки=160; жиры=80")
        == "ok"
    )
    assert click(factory, config, "save-pins", "confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.latest_weight() == pytest.approx(76.2)
        assert app.target_values(app.target()) == {
            "kcal": 2200,
            "protein": 160,
            "fat": 80,
            "carbs": 210,
        }
        assert app.target_preferences() == {"kcal": 2200, "protein": 160, "fat": 80}
    assert click(factory, config, "target-form-again", "form:pins") == "ok"
    assert handle_event(factory, config, OWNER, "pin-carbs", NOW, raw="углеводы=210") == "ok"
    assert click(factory, config, "save-all-pins", "confirm") == "ok"
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        assert app.target_preferences() == {"kcal": 2200, "protein": 160, "fat": 80, "carbs": 210}
        assert not db.scalar(select(Job).where(Job.kind.in_(("recognize", "profile", "voice"))))
        assert not db.scalar(select(ModelCost))


def test_legacy_model_operations_are_rejected_in_food_worker(factory, monkeypatch, tmp_path):
    config = real_settings(False, tmp_path)
    enroll_real(factory, config)
    monkeypatch.setattr("nutrium.worker.now", lambda: NOW)
    candidates = []
    calls = http_model(monkeypatch, candidates)
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER, NOW)
        target = app.target_values(app.target())
    for index, forbidden in enumerate(
        [
            {"kind": "answer", "text": "Произвольный ответ"},
            {"kind": "clarify", "text": "Произвольный ответ"},
            {"kind": "manual_target", "pins": {"kcal": 900}},
            {"kind": "weight", "value": 80},
            {"kind": "height", "value": 175},
            {"kind": "history"},
            {"kind": "profile_settings"},
            {"kind": "statistics"},
            {"kind": "repeat"},
            {"kind": "reference"},
            {"kind": "meal_save", "query": "Яблоко"},
            {"kind": "meal_edit", "query": "Яблоко"},
            {"kind": "edit_record", "query": "Яблоко", "amount": 50},
            {"kind": "report"},
        ]
    ):
        candidates[:] = [{"kind": "food", "foods": [FOOD.model_dump()]}, forbidden]
        key = f"injection-{index}"
        assert handle_event(factory, config, OWNER, key, NOW, raw="Яблоко 100 г") == "ok"
        run_recognition(factory, config, key)
        with factory() as db:
            app = Diary.for_chat(db, config, OWNER, NOW)
            assert app.presentation.screen["name"] == "food_reply"
            assert not app.open_drafts()
            assert not app.entries(app.day_at(NOW))
            assert app.target_values(app.target()) == target
            assert app.latest_weight() is None
    assert len(calls) == 14
    assert all(
        set(call)
        <= {
            "text",
            "mode",
            "calendar_today",
            "entry_mode",
            "previous_food_turns",
            "previous_images",
            "voice_available",
            "clarification",
            "foods",
        }
        for call in calls
    )


@pytest.mark.parametrize("pilot", [False, True], ids=["ordinary", "trusted-pilot"])
def test_real_mode_parity(factory, tmp_path, monkeypatch, pilot):
    config = real_settings(
        pilot, tmp_path, food_quota=1, provider_calls_per_account=1, provider_calls_global=2
    )
    # The deployment guard still requires the closed beta for real polling. These
    # ordinary-account events exercise the same application code without the entry gate.
    if pilot:
        config.check_deployment()
    owner = enroll_real(factory, config)
    clock = [NOW]
    monkeypatch.setattr("nutrium.worker.now", lambda: clock[0])
    calls = http_model(monkeypatch, [{"kind": "food", "foods": [FOOD.model_dump()]}])
    assert (
        handle_event(
            factory,
            config,
            OWNER,
            "album-cap",
            NOW,
            photo=[f"image-{i}" for i in range(9)],
        )
        == "error"
    )
    assert (
        handle_event(
            factory,
            config,
            OWNER,
            "voice-cap",
            NOW,
            voice={"file": "voice", "duration": 121, "size": 100},
        )
        == "error"
    )
    assert handle_event(factory, config, OWNER, "first", NOW, raw="яблоко сто граммов") == "ok"
    run_recognition(factory, config, "first")
    assert click(factory, config, "confirm-first", "confirm") == "ok"
    with factory.begin() as db:
        app = Diary.open(db, config, owner, NOW)
        assert app.access() == ("paid" if pilot else "trial")
        assert app.account.trial_until == (None if pilot else NOW + timedelta(days=10))
        # Simulate a persisted override from the old admin interface.
        app.account.settings = {**app.account.settings, "beta_quotas": {"food": 100}}
    if pilot:
        assert handle_event(factory, config, OWNER, "admin", NOW, raw="/admin") == "error"
        assert click(factory, config, "old-limit-button", "admin_limit:food:100") == "error"
        assert click(factory, config, "return", "today") == "ok"
    assert handle_event(factory, config, OWNER, "day-limit", NOW, raw="огурец") == "ok"
    run_recognition(factory, config, "day-limit")
    with factory() as db:
        app = Diary.open(db, config, owner, NOW)
        assert "Лимит распознаваний исчерпан" in app.presentation.screen.get(
            "text", app.presentation.screen.get("error", "")
        )
    clock[0] = NOW + timedelta(hours=17)
    assert handle_event(factory, config, OWNER, "rolling-limit", clock[0], raw="огурец") == "ok"
    run_recognition(factory, config, "rolling-limit")
    with factory() as db:
        app = Diary.open(db, config, owner, clock[0])
        assert "Автоматическое распознавание временно недоступно" in app.presentation.screen.get(
            "text", app.presentation.screen.get("error", "")
        )
        assert db.scalar(select(func.count()).select_from(ModelCost)) == 1
    assert len(calls) == 1
    for chat in (OWNER + 1, OWNER + 2):
        enroll_real(factory, config, chat)
        key = f"global-budget-{chat}"
        assert handle_event(factory, config, chat, key, clock[0], raw="груша") == "ok"
        run_recognition(factory, config, key)
    with factory() as db:
        app = Diary.for_chat(db, config, OWNER + 2, clock[0])
        assert "Автоматическое распознавание временно недоступно" in app.presentation.screen.get(
            "text", app.presentation.screen.get("error", "")
        )
        assert db.scalar(select(func.count()).select_from(ModelCost)) == 2
    assert len(calls) == 2
    assert (
        handle_event(factory, config, OWNER, "expired", NOW + timedelta(days=10), raw="/start")
        == "ok"
    )
    with factory() as db:
        app = Diary.open(db, config, owner, NOW + timedelta(days=10))
        assert app.access() == ("paid" if pilot else "expired")
        assert app.presentation.screen["name"] == ("today" if pilot else "access")


@pytest.mark.parametrize("pilot", [False, True])
def test_real_mode_supports_growth_targets_in_both_entitlement_modes(factory, tmp_path, pilot):
    config = real_settings(pilot, tmp_path)
    with factory.begin() as db:
        app = Diary.for_chat(db, config, OWNER, NOW, create=True)
        profile = PROFILE.model_copy(update={"birth": NOW.date().replace(year=2010)})
        target, _ = app.target_plan(profile)
        app.confirm_profile(profile, target)
        assert app.mode == "standard"
        assert app.target().kcal == target.kcal
        assert app.personal_guidance
        assert app.adaptive_profile() is not None
        assert app.access() == ("paid" if pilot else "trial")


@pytest.mark.parametrize("pilot", [False, True])
def test_standard_paid_entitlement_keeps_ordinary_quota_and_expiry(
    factory, tmp_path, monkeypatch, pilot
):
    config = real_settings(pilot, tmp_path, food_quota=1, provider_calls_per_account=1)
    owner = enroll_real(factory, config)
    grant_until = NOW + timedelta(days=45)
    later = NOW + timedelta(days=30)
    with factory.begin() as db:
        app = Diary.open(db, config, owner, NOW)
        app.account.paid_until = grant_until
    monkeypatch.setattr("nutrium.worker.now", lambda: later)
    calls = http_model(monkeypatch, [{"kind": "food", "foods": [FOOD.model_dump()]}])
    assert handle_event(factory, config, OWNER, "paid-meal", later, raw="Яблоко") == "ok"
    run_recognition(factory, config, "paid-meal")
    assert click(factory, config, "paid-confirm", "confirm", at=later) == "ok"
    assert handle_event(factory, config, OWNER, "paid-limit", later, raw="Огурец") == "ok"
    run_recognition(factory, config, "paid-limit")
    with factory() as db:
        app = Diary.open(db, config, owner, later)
        assert app.access() == "paid"
        assert app.account.trial_until == (None if pilot else NOW + timedelta(days=10))
        assert "Лимит распознаваний исчерпан" in app.presentation.screen.get(
            "text", app.presentation.screen.get("error", "")
        )
        assert len(calls) == 1
    with factory() as db:
        assert Diary.open(db, config, owner, grant_until).access() == (
            "paid" if pilot else "expired"
        )


def test_real_closed_pilot_runtime_and_commercial_readiness_are_separate(tmp_path):
    from nutrium.config import TEMPORARY_LINK

    settings = real_settings(True, tmp_path, catalog_enabled=True)
    settings.check_deployment()
    assert set(settings.legal_links.values()) == {TEMPORARY_LINK}
    assert settings.support_url == TEMPORARY_LINK
    assert not settings.published_legal_version
    assert len(settings.commercial_launch_gaps()) == 4
    assert (
        settings.food_quota,
        settings.provider_calls_per_account,
        settings.provider_calls_global,
    ) == (12, 120, 1200)
    with pytest.raises(RuntimeError, match="request-history"):
        settings.model_copy(update={"polza_history_verified": False}).check_deployment()
    with pytest.raises(RuntimeError, match="deletion journal"):
        settings.model_copy(update={"deletion_journal": ""}).check_deployment()
    with pytest.raises(RuntimeError, match="allowlist"):
        settings.model_copy(update={"pilot": False}).check_deployment()


def test_pilot_access_is_free_after_onboarding_while_allowlisted(factory, tmp_path):
    settings = real_settings(True, tmp_path)
    with factory.begin() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW, create=True)
        assert app.access() == "onboarding" and app.account.paid_until is None
        app.confirm_profile(PROFILE, app.target_plan(PROFILE)[0])
        assert app.access() == "paid" and app.account.paid_until is None

    with factory.begin() as db:
        future = NOW + timedelta(days=180)
        assert Diary.for_chat(db, settings, OWNER, future).access() == "paid"
        assert Diary.for_chat(db, settings, OWNER + 9, NOW, create=True) is None
        removed = settings.model_copy(update={"allowlist": str(OWNER + 9)})
        assert Diary.for_chat(db, removed, OWNER, future).access() == "blocked"


@pytest.mark.parametrize("published", [False, True])
def test_welcome_notice_and_acceptance_version(factory, tmp_path, published):
    from nutrium.config import TEMPORARY_LINK
    from nutrium.screens import access_screen, legal_screen, welcome_screen
    from nutrium.telegram import rich

    options = {"legal_document_version": "fixture-v1"}
    if published:
        for key in ("terms", "user_agreement", "privacy_policy", "data_processing", "data_consent"):
            options[f"{key}_url"] = f"https://example.test/{key}"
        options["data_processing_review"] = "review-fixture"
    settings = real_settings(True, tmp_path, catalog_enabled=True, **options)
    with factory.begin() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW, create=True)
        app.show("start")
        app.presentation.message_id = 100
        screen = welcome_screen(app)
        html = rich(screen).html
        legal = rich(legal_screen(app)).html
        assert ("Документы готовятся" in legal) is not published
        assert ("Нажимая «Начать»" in html) is published
        assert "Polza" not in html and "Open Food Facts" not in html
        assert "Polza" in legal and "Open Food Facts" in legal
        assert "Поддержка" not in html
        assert access_screen(app).links[0][1] == TEMPORARY_LINK
        action = screen.buttons[0][0][1]
    if published:
        assert click(factory, settings, "old-screen", "onboard") == "ok"
        with factory() as db:
            app = Diary.for_chat(db, settings, OWNER, NOW)
            assert app.presentation.screen["name"] == "start"
            assert not app.record("legal_acceptance", "fixture-v1")
    assert click(factory, settings, "start-form", action) == "ok"
    with factory() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        assert app.presentation.screen["name"] == "onboard"
        row = app.record("legal_acceptance", "fixture-v1")
        assert bool(row) is published
        if row:
            assert row.data["links"] == settings.legal_links


def test_failed_journal_write_does_not_delete_the_account(factory, tmp_path, caplog):
    from pathlib import Path

    from nutrium.domain import RuleError
    from nutrium.storage import Account

    settings = real_settings(True, tmp_path)
    owner = enroll_real(factory, settings)
    Path(settings.deletion_journal).unlink()
    with pytest.raises(RuleError, match="Удаление не удалось"), factory.begin() as db:
        app = Diary.for_chat(db, settings, OWNER, NOW)
        app.delete_account()
    with factory() as db:
        assert db.get(Account, owner) is not None
    assert "Deletion journal write failed" in caplog.text


def test_photo_recognition_has_its_own_output_budget(tmp_path):
    settings = real_settings(False, tmp_path)
    budgets = []

    def respond(request):
        budgets.append(json.loads(request.content)["max_completion_tokens"])
        return httpx.Response(200, json={"choices": [{"finish_reason": "length"}]})

    transport = httpx.MockTransport(respond)
    image = polza(settings, "mini_food", {"text": "Перенеси все блюда"}, b"image", transport=transport)
    text = polza(settings, "mini_food", {"text": "Яблоко"}, transport=transport)
    assert budgets == [6144, 1600]
    assert image.value is text.value is None
    assert image.metrics["result"] == text.metrics["result"] == "output_limit"
