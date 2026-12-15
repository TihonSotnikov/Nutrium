from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from nutrium.application import Diary
from nutrium.config import Settings
from nutrium.domain import DailyFact, ProfileData, RuleError, Target, eer, estimate_expenditure
from nutrium.policy import plan_target, profile_mode, resting_energy, validate_target
from nutrium.storage import Job

TODAY = date(2026, 11, 28)
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
OWNER = 2
PROFILE = ProfileData(
    birth=date(2006, 11, 28),
    sex="male",
    height=187,
    weight=76,
    activity="low",
    strength_sessions=3,
    goal="lose",
)


def plan(profile=PROFILE, *, pins=None, synthetic=True, **kwargs):
    return plan_target(profile, TODAY, synthetic=synthetic, pins=pins, **kwargs)


def test_adult_reference_and_revised_policy():
    maintenance = 581.47 - 10.83 * 20 + 8.30 * 187 + 14.94 * 76
    assert maintenance == pytest.approx(3052.41)
    assert eer(PROFILE, TODAY)[0] == pytest.approx(maintenance)
    assert resting_energy(PROFILE, 20) == pytest.approx(1833.75)
    target, details = plan()
    # The narrower adult default is 10% rather than 15%; practical rounding keeps the scale.
    assert target == Target(kcal=2750, protein=167, fat=78, carbs=345)
    assert details["maintenance"] == pytest.approx(maintenance)
    alternative, _ = plan(PROFILE.model_copy(update={"activity": "inactive"}))
    assert alternative.kcal < target.kcal


def test_overrides_preserve_exact_manual_values_and_validate_before_write():
    target, _ = plan(pins={"kcal": 2750, "protein": 160, "fat": 71})
    assert (target.kcal, target.protein, target.fat) == (2750, 160, 71)
    validate_target(PROFILE, TODAY, target, {"protein": 160}, synthetic=True)
    manual, _ = plan(pins={"kcal": 2200, "protein": 160})
    assert (manual.kcal, manual.protein) == (2200, 160)
    for pins in (
        {"kcal": 1300},
        {"protein": 20},
        {"kcal": 2200, "protein": 160, "fat": 80, "carbs": 250},
    ):
        with pytest.raises(RuleError):
            plan(pins=pins)
    assert plan(pins={"protein": 160})[0].protein == 160
    assert plan()[0].protein == 167


@pytest.mark.parametrize(
    "age,synthetic,allowed",
    [
        (13, False, False),
        (13, True, False),
        (14, False, True),
        (17, False, True),
        (14, True, True),
        (17, True, True),
        (18, False, True),
        (19, False, True),
    ],
)
def test_growth_targets_and_minimum_age(age, synthetic, allowed):
    profile = PROFILE.model_copy(
        update={
            "birth": None,
            "age_years": age,
            "age_as_of": TODAY,
            "goal": "maintain",
        }
    )
    assert profile.age(TODAY + timedelta(days=370)) == age
    if allowed:
        target, details = plan(profile, synthetic=synthetic)
        if age <= 18:
            # Independent low-activity male growth-row substitution and added growth energy.
            expected = 19.12 + 3.68 * age + 8.62 * 187 + 20.28 * 76 + 20
            assert details["maintenance"] == pytest.approx(expected)
            assert target.fat * 9 >= target.kcal * 0.25
            loss, _ = plan(profile.model_copy(update={"goal": "lose"}), synthetic=synthetic)
            gain, _ = plan(profile.model_copy(update={"goal": "gain"}), synthetic=synthetic)
            assert loss.kcal < expected < gain.kcal
            manual, _ = plan(profile, synthetic=synthetic, pins={"kcal": target.kcal})
            assert manual.kcal == target.kcal
            adjusted, details = plan(profile, synthetic=synthetic, maintenance=expected + 150)
            assert adjusted.kcal > target.kcal
            assert details["observed_maintenance"] == expected + 150
        else:
            assert eer(profile, TODAY)[1].startswith("19+")
    else:
        assert profile_mode(profile, TODAY, synthetic=synthetic) == "tracker"
        with pytest.raises(RuleError):
            plan(profile, synthetic=synthetic)


@pytest.mark.parametrize(
    "changes",
    [
        {"birth": date(2027, 3, 1)},
        {"height": 74},
        {"weight": 16},
        {"weight": 42},
        {"weight": 1500},
        {"goal_weight": 50},
        {"goal_weight": 80},
        {"pace": 0.2},
        {"pace": -1e308},
        {"risk": "pregnancy"},
        {"risk": "lactation"},
        {"risk": "other"},
        {"personalization": False},
        {"activity": None},
        {"birth": None},
    ],
)
def test_rejects_invalid_or_ineligible_personal_targets(changes):
    with pytest.raises(RuleError):
        plan(PROFILE.model_copy(update=changes))


@pytest.mark.parametrize("risk", ["other", "pregnancy", "lactation", "eating_disorder"])
def test_legacy_health_disclosure_disables_goals_and_jobs(factory, risk):
    settings = Settings(allowlist=str(OWNER))
    with factory.begin() as db:
        app = Diary.open(db, settings, OWNER, NOW, create=True)
        target, _ = app.target_plan(PROFILE)
        app.confirm_profile(PROFILE, target)
        assert app.account.settings["report"]["weekday"] == 6
        assert app.personal_guidance
        assert app.target()
        before = app.new_measure("weight", 76)
        day = app.day_at(NOW)
        report = app.job("report", "future-report", {"personal": True})
        weighing = app.job("reminder", "future-weighing", {"kind": "weight"})
        app.account.profile = {**app.account.profile, "risk": risk}
        app.deactivate_personal()
        assert not app.can_weigh and not app.personal_guidance and app.profile_review_required
        assert app.target() is None
        with pytest.raises(RuleError, match="профиль"):
            app.log_weight(75, day=day)
        assert before.state == "canceled"
        assert report.status == "canceled"
        assert weighing.status == "canceled"
        assert not db.scalars(select(Job).where(Job.status == "ready")).first()
    with factory.begin() as db:
        app = Diary.open(db, settings, OWNER, NOW)
        assert app.target() is None and app.account.active_target is None


def test_legacy_personalization_optout_requires_review(factory):
    settings = Settings(allowlist=str(OWNER))
    with factory.begin() as db:
        app = Diary.open(db, settings, OWNER, NOW, create=True)
        app.confirm_profile(PROFILE, app.target_plan(PROFILE)[0])
        app.log_weight(75)
        with pytest.raises(RuleError):
            app.confirm_profile(PROFILE.model_copy(update={"personalization": False}), None)
        app.account.profile = {**app.account.profile, "personalization": False}
        assert app.mode == "tracker" and not app.personal_guidance
        assert not app.can_weigh and app.profile_review_required
        with pytest.raises(RuleError, match="профиль"):
            app.log_weight(76)
        assert app.latest_weight() == 75


def test_profile_goal_change_preserves_learning_and_activity_change_reanchors(factory):
    config = Settings(allowlist=str(OWNER))
    with factory.begin() as db:
        app = Diary.open(db, config, OWNER, NOW, create=True)
        target = app.target_plan(PROFILE)[0]
        app.confirm_profile(PROFILE, target)
        period_id = app.account.observation["id"]
        published = app.record(
            "check", "fixture", {"estimate": 2900, "window_end_at": NOW.isoformat()}
        )
        app.account.observation = {
            **app.account.observation,
            "estimate": 2900,
            "published": published.id,
        }
        maintain = PROFILE.model_copy(update={"goal": "maintain"})
        target, details = app.target_plan(maintain)
        assert details["maintenance"] == 2900
        app.confirm_profile(maintain, target)
        assert app.account.observation["id"] == period_id
        assert app.target().kcal == 2900
        changed = maintain.model_copy(update={"activity": "active"})
        target, details = app.target_plan(changed)
        assert details["maintenance"] == pytest.approx(eer(changed, TODAY)[0])
        app.confirm_profile(changed, target)
        assert app.account.observation["id"] != period_id
        assert app.account.observation["estimate"] is None
        with pytest.raises(RuleError):
            app.confirm_profile(changed.model_copy(update={"sex": None}))
        assert app.target() is not None


def test_goal_reached_gets_explicit_maintenance_confirmation(factory):
    from sqlalchemy import select

    from nutrium.scheduling import queue_due
    from nutrium.storage import Draft, Job

    settings = Settings(allowlist=str(OWNER))
    profile = PROFILE.model_copy(update={"goal_weight": 74})
    with factory.begin() as db:
        app = Diary.open(db, settings, OWNER, NOW, create=True)
        app.confirm_profile(profile, app.target_plan(profile)[0])
        old = app.target()
        now = app.now
        app.now = now + timedelta(days=7)
        app.measure(app.day_at(app.now), "weight", 73.9)
        assert app.proposal() is None
        for offset in (2, 5):
            app.measure(app.day_at(now + timedelta(days=offset)), "weight", 73.9)
        queue_due(app)
        job = db.scalar(select(Job).where(Job.kind == "proposal"))
        draft = app.owned(Draft, job.data["draft"])
        assert app.proposal_valid(draft.data)
        assert draft and draft.data["goal_profile"]["goal"] == "maintain"
        assert app.profile.goal == "lose" and app.target().id == old.id
        app.confirm(draft.id, draft.version)
        assert app.profile.goal == "maintain"
        assert app.target().id != old.id


def test_estimate_matches_elapsed_time_and_splits_at_known_gaps():
    durations = [1, 1, 23 / 24, 1, 1, 25 / 24, 0.5, 1.5] * 4
    facts, elapsed = [], 0
    for duration in durations:
        facts.append(DailyFact(elapsed, 3150 * duration, True, None, 2400, 76, duration))
        elapsed += duration
    result = estimate_expenditure(facts, prior=2400, current=2400)
    assert result["estimate"] == pytest.approx(3150)
    facts[15] = replace(facts[15], kcal=120, status="incomplete")
    assert estimate_expenditure(facts, prior=2400, current=2400)["estimate"] == pytest.approx(3150)
    for index in (7, 17, 25):
        facts[index] = replace(facts[index], kcal=0, has_food=False)
    assert "estimate" not in estimate_expenditure(facts, prior=2400, current=2400)


def test_truthful_low_intake_is_used_and_implausible_raw_trend_is_rejected():
    kcal = (950, 3150)
    weight, facts = 76, []
    for elapsed in range(35):
        intake = kcal[elapsed % 2]
        facts.append(DailyFact(elapsed, intake, True, None, 2600, weight))
        weight += (intake - 2050) / 7500
    result = estimate_expenditure(facts, prior=2500, current=2500)
    assert result["n"] == 35 and result["estimate"] == pytest.approx(2050)
    impossible = [replace(fact, kcal=2400, weight=95 - fact.number) for fact in facts]
    result = estimate_expenditure(impossible, prior=2500, current=2500)
    assert result["observation"] == pytest.approx(9900)
    assert "estimate" not in result


def test_manual_macro_compatibility_and_training_continuity():
    for pins in (
        {"kcal": 2200, "protein": 160, "fat": 80},
        {"kcal": 2200, "protein": 160, "fat": 80, "carbs": 210},
    ):
        assert plan(pins=pins)[0] == Target(kcal=2200, protein=160, fat=80, carbs=210)
    with pytest.raises(RuleError, match="углеводы дают 2240 ккал"):
        plan(pins={"kcal": 2200, "protein": 160, "fat": 80, "carbs": 220})
    with pytest.raises(RuleError, match="жиров"):
        plan(pins={"kcal": 2200, "fat": 20})
    base = PROFILE.model_copy(update={"strength_sessions": None, "training_kind": "strength"})
    protein = plan(base)[0].protein
    assert protein > plan(base.model_copy(update={"training_kind": None}))[0].protein
    for count in (1, 2, 6):
        assert plan(base.model_copy(update={"strength_sessions": count}))[0].protein == protein
    endurance = base.model_copy(update={"training_kind": "running"})
    assert 90 < plan(endurance)[0].protein < protein
    assert (
        plan(
            base.model_copy(update={"training_kind": "mixed", "strength": True, "endurance": True})
        )[0].protein
        == protein
    )


@pytest.mark.parametrize(
    "goal,base,current,expected,exceptional",
    [
        ("lose", 2550, 2725, 2375, False),
        ("lose", 2550, 2400, 2300, False),
        ("lose", 2550, 2899, 2549, False),
        ("lose", 2550, 2900, 2549, True),
        ("gain", 3500, 3325, 3675, False),
        ("gain", 3500, 3400, 3675, False),
        ("gain", 3500, 3151, 3501, False),
        ("gain", 3500, 3150, 3501, True),
    ],
)
def test_adaptive_step_ceiling_and_nearest_exception(goal, base, current, expected, exceptional):
    profile = PROFILE.model_copy(update={"goal": goal})
    pins = {"protein": 160}
    calculated, _ = plan(profile, pins=pins, maintenance=base)
    proposed, details = plan(profile, pins=pins, maintenance=base, step_from=current)
    assert proposed.kcal == expected and proposed.protein == pins["protein"]
    assert details["transition"] is exceptional
    assert (abs(proposed.kcal - current) > 350) is exceptional
    assert min(current, calculated.kcal) <= proposed.kcal <= max(current, calculated.kcal)


@pytest.mark.parametrize(
    "age,sex,expected",
    [
        (16, "male", (2684.53, 2849.66, 3144.53, 3501.86)),
        (16, "female", (2236.53, 2478.12, 2637.41, 2967.78)),
        (44, "male", (2276.35, 2465.47, 2645.55, 2878.84)),
        (44, "female", (1992.31, 2160.75, 2297.57, 2545.64)),
    ],
)
def test_published_eer_rows_against_independent_references(age, sex, expected):
    for activity, kcal in zip(("inactive", "low", "active", "very"), expected):
        profile = ProfileData(
            age_years=age,
            age_as_of=TODAY,
            sex=sex,
            height=171,
            weight=63,
            activity=activity,
        )
        assert eer(profile, TODAY)[0] == pytest.approx(kcal)


def test_new_absolute_and_individual_calorie_floors():
    small = PROFILE.model_copy(update={"sex": "female", "height": 150, "weight": 48})
    assert resting_energy(small, 20) * 0.75 < 1201
    with pytest.raises(RuleError, match="1201"):
        plan(small, pins={"kcal": 1200})
    assert plan(small, pins={"kcal": 1201})[0].kcal == 1201

    assert resting_energy(PROFILE, 20) * 0.75 == 1375.3125
    with pytest.raises(RuleError, match="1376"):
        plan(pins={"kcal": 1375})
    assert plan(pins={"kcal": 1376}, synthetic=False)[0].kcal == 1376
    # Check the implemented shared absolute floor separately from the adult REE guard.
    # These are policy-boundary regressions, not recommended individual intakes.
    youth = PROFILE.model_copy(update={"birth": date(2009, 11, 28), "goal": "maintain"})
    with pytest.raises(RuleError, match="1201"):
        plan(youth, pins={"kcal": 1200}, synthetic=False)
    assert plan(youth, pins={"kcal": 1201}, synthetic=False)[0].kcal == 1201
    assert plan(pins={"kcal": 2200, "protein": 160, "fat": 80})[0] == Target(
        kcal=2200, protein=160, fat=80, carbs=210
    )


def test_high_calorie_automatic_manual_and_adaptive_targets():
    profile = PROFILE.model_copy(
        update={"height": 250, "weight": 240, "activity": "very", "goal": "maintain"}
    )
    automatic, _ = plan(profile, synthetic=False)
    assert automatic.kcal == 7750
    assert plan(profile, pins={"kcal": 10_500})[0].kcal == 10_500
    proposal, details = plan(profile, maintenance=8000, step_from=automatic.kcal)
    assert proposal.kcal == 8000 and not details["transition"]
    proposal, details = plan(profile, maintenance=8500, step_from=automatic.kcal)
    assert proposal.kcal == 8475 and details["transition"]
    for estimate in (0, float("nan"), float("inf"), 100_000):
        with pytest.raises(RuleError):
            plan(profile, maintenance=estimate)


def test_technical_storage_range_and_bounded_macro_selection(monkeypatch):
    from nutrium import policy
    from nutrium.domain import TARGET_STORAGE_MAX

    candidates = policy.fat_candidates

    def limited(*args):
        result = candidates(*args)
        assert len(result) <= 260
        return result

    monkeypatch.setattr(policy, "fat_candidates", limited)
    target, _ = plan(pins={"kcal": TARGET_STORAGE_MAX, "protein": 160})
    assert target.kcal == TARGET_STORAGE_MAX and target.protein == 160
    assert abs(policy.macro_energy(target.model_dump()) - target.kcal) <= 4
    with pytest.raises(RuleError, match="сохранения"):
        plan(pins={"kcal": TARGET_STORAGE_MAX + 1})
    with pytest.raises(RuleError):
        plan(pins={"protein": TARGET_STORAGE_MAX})

    fixtures = [
        (10_001, {"kcal": 10_001}),
        (40_000, {"kcal": 40_000, "carbs": 4700}),
        (23_203, {"kcal": 23_203, "protein": 790}),
        (5001, {"kcal": 5001, "fat": 220}),
    ]
    fast = [plan(pins=pins)[0] for _, pins in fixtures]
    monkeypatch.setattr(
        policy,
        "fat_candidates",
        lambda energy, preferred, ranges, fat: range(ranges["fat"][0], ranges["fat"][1] + 1),
    )
    assert fast == [plan(pins=pins)[0] for _, pins in fixtures]


@pytest.mark.parametrize(
    ("goal", "values"),
    [
        ("maintain", (3025, 150, 85, 415)),
        ("gain", (3189, 150, 89, 447)),
        ("lose", (2734, 165, 74, 352)),
    ],
)
def test_approved_adult_resistance_example_and_manual_calorie_balance(goal, values):
    profile = PROFILE.model_copy(
        update={
            "goal": goal,
            "weight": 75,
            "training_kind": "strength",
            "training_sessions": 2,
            "training_minutes": 90,
            "training_intensity": "vigorous",
        }
    )
    target, _ = plan(profile)
    assert (target.kcal, target.protein, target.fat, target.carbs) == values
    assert plan(profile, pins={"kcal": 3000})[0].protein == 165
    assert plan(profile, pins={"kcal": 3013})[0].protein == 150
    assert plan(profile, pins={"kcal": 3190})[0].protein == 150
    assert plan(profile, pins={"kcal": 3190, "protein": 160})[0].protein == 160
