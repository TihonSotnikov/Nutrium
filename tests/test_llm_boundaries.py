import json
from datetime import timedelta

import httpx
import pytest
from test_workflows import NOW, OWNER, PROFILE

from nutrium.config import Settings
from nutrium.integrations import polza
from nutrium.telegram_identity import TelegramDiary as Diary


def real_settings(pilot, tmp_path, **kwargs):
    journal = tmp_path / "deletions.jsonl"
    journal.touch(exist_ok=True)
    return Settings(
        _env_file=None,
        pilot=pilot,
        synthetic=False,
        allowlist=f"{OWNER},{OWNER + 1},{OWNER + 2}" if pilot else "",
        admin_ids=str(OWNER) if pilot else "",
        beta_tools=pilot,
        telegram_token="unused-real-mode-token",
        miniapp_url="https://example.test",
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
        return app.owner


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
    from nutrium.storage import PilotTester

    settings = real_settings(True, tmp_path).model_copy(update={"admin_ids": str(OWNER + 1)})
    with factory.begin() as db:
        assert Diary.for_chat(db, settings, OWNER, NOW, create=True) is None
        db.add(PilotTester(chat=OWNER))
        db.flush()
        app = Diary.for_chat(db, settings, OWNER, NOW, create=True)
        assert app.access() == "onboarding" and app.account.paid_until is None
        app.confirm_profile(PROFILE, app.target_plan(PROFILE)[0])
        assert app.access() == "paid" and app.account.paid_until is None

    with factory.begin() as db:
        future = NOW + timedelta(days=180)
        assert Diary.for_chat(db, settings, OWNER, future).access() == "paid"
        assert Diary.for_chat(db, settings, OWNER + 9, NOW, create=True) is None
        db.delete(db.get(PilotTester, OWNER))
        db.flush()
        assert Diary.for_chat(db, settings, OWNER, future).access() == "blocked"


@pytest.mark.parametrize(
    "url", ["", "http://example.test", "https://user:pass@example.test", "https://example.test?x=1"]
)
def test_deployment_requires_safe_miniapp_url(tmp_path, url):
    config = real_settings(True, tmp_path).model_copy(update={"miniapp_url": url})
    with pytest.raises(RuntimeError, match="MINIAPP_URL"):
        config.check_deployment()


def test_miniapp_records_only_current_published_legal_acceptance(factory, tmp_path):
    from test_miniapp_stage2 import PROFILE as MINI_PROFILE

    from nutrium.domain import RuleError
    from nutrium.mini_service import dispatch

    config = real_settings(True, tmp_path).model_copy(
        update={
            "legal_document_version": "v1",
            "data_processing_review": "reviewed",
            **{
                key: "https://example.test/legal"
                for key in (
                    "terms_url",
                    "user_agreement_url",
                    "privacy_policy_url",
                    "data_processing_url",
                    "data_consent_url",
                )
            },
        }
    )
    with factory.begin() as db:
        app = Diary.for_chat(db, config, OWNER, NOW, create=True)
        assert dispatch(app, "bootstrap", {})["legal_version"] == "v1"
        draft = dispatch(app, "profile_preview", {"profile": MINI_PROFILE})
        data = {
            "id": draft["id"],
            "version": draft["version"],
            "use_target": True,
            "scope_version": 1,
        }
        with pytest.raises(RuleError, match="актуальными документами"):
            dispatch(app, "profile_confirm", {**data, "legal_version": "v0"})
        assert app.record("legal_acceptance", "v1") is None
        dispatch(app, "profile_confirm", {**data, "legal_version": "v1"})
        assert app.record("legal_acceptance", "v1").data["links"] == config.legal_links
        assert app.access() == "paid"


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


def test_text_and_photo_recognition_share_the_output_budget(tmp_path):
    settings = real_settings(False, tmp_path)
    budgets = []

    def respond(request):
        body = json.loads(request.content)
        budgets.append((body.get("max_tokens"), body.get("max_completion_tokens")))
        return httpx.Response(200, json={"choices": [{"finish_reason": "length"}]})

    transport = httpx.MockTransport(respond)
    image = polza(
        settings, "mini_food", {"text": "Перенеси все блюда"}, b"image", transport=transport
    )
    text = polza(settings, "mini_food", {"text": "Яблоко"}, transport=transport)
    assert budgets == [(6144, None), (None, 6144)]
    assert image.value is text.value is None
    assert image.metrics["result"] == text.metrics["result"] == "output_limit"
