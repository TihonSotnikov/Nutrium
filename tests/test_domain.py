from datetime import UTC, date, datetime, time
from itertools import product

import pytest

from nutrium.domain import (
    DailyFact,
    Food,
    Nutrition,
    ProfileData,
    RuleError,
    boundary,
    diary_label,
    eer,
    local_instant,
)
from nutrium.inputs import recipe_input
from nutrium.integrations import gtin
from nutrium.recognition import Label
from validation.baseline import calorie_goal, evaluate_window, solve_macros, step_estimate


@pytest.mark.parametrize(
    "age,expected",
    list(zip((13, 14, 17, 18, 19), ("tracker", "standard", "standard", "standard", "standard"))),
)
def test_profile_age_permissions(age, expected):
    today = date(2026, 11, 25)
    profile = ProfileData(birth=date(today.year - age, 11, 25))
    assert profile.mode(today) == expected
    assert profile.model_copy(update={"risk": "pregnancy"}).mode(today) == "tracker"
    assert profile.age(date(2026, 11, 24)) == age - 1


@pytest.mark.parametrize(
    "age,sex,values",
    [
        (18, "male", [2966.78, 3177.96, 3511.35, 3926.64]),
        (18, "female", [2472.74, 2725.31, 2918.65, 3258.26]),
        (30, "male", [2655.67, 2871.07, 3046.77, 3400.27]),
        (30, "female", [2282.45, 2463.97, 2602.65, 2876.13]),
    ],
)
def test_dri_rows(age, sex, values):
    today = date(2026, 11, 25)
    for activity, expected in zip(("inactive", "low", "active", "very"), values):
        profile = ProfileData(
            birth=date(today.year - age, 1, 1), sex=sex, height=180, weight=75, activity=activity
        )
        result, row = eer(profile, today)
        assert result == pytest.approx(expected, abs=0.011)
        assert row == f"{'14-18' if age < 19 else '19+'}:{sex}:{activity}"


def test_exact_macro_solver_and_pace():
    target = solve_macros(2200, 152, 30, {"kcal": 2200, "protein": 152})
    assert (target.kcal, target.protein, target.fat, target.carbs) == (2200, 152, 60, 263)
    with pytest.raises(RuleError):
        solve_macros(2200, 152, 30, {"kcal": 2200, "fat": 61})
    target = solve_macros(2200, 152, 30, {"fat": 61})
    assert target.kcal == 2201
    assert calorie_goal(2600, "lose", -0.3) == (2270, False)
    assert calorie_goal(2600, "gain", 2) == (2900, True)


def test_local_time_and_boundary():
    ny = "America/New_York"
    assert local_instant(date(2026, 3, 8), time(2, 30), ny) == datetime(2026, 3, 8, 7, tzinfo=UTC)
    assert local_instant(date(2026, 11, 1), time(1, 30), ny) == datetime(
        2026, 11, 1, 5, 30, tzinfo=UTC
    )
    zone = "Asia/Novosibirsk"
    instant = boundary(date(2026, 11, 25), 240, zone)
    assert diary_label(instant, 240, zone) == date(2026, 11, 25)


def test_label_portion_energy_and_recipe():
    label = Label(
        name="Йогурт", energy=250, protein=4, fat=5, carbs=6, consumed_amount=40, package_mass=180
    )
    values = label.pending()
    food = Food(
        name=values["name"],
        amount=values["amount"],
        unit="g",
        basis_amount=values["basis_amount"],
        basis_unit="g",
        basis=Nutrition(**values["nutrition"]),
    )
    assert food.actual().kcal == 100
    assert label.model_copy(update={"package_mass": 200}).pending()["basis_amount"] == 100
    assert food.change(amount=60).actual().kcal == 150
    corrected = food.change(amount=60).correct({"kcal": 155})
    assert corrected.change(amount=120).actual().kcal == 310
    assert Label(name="Этикетка", energy=418.4, energy_unit="kJ").pending()["nutrition"][
        "kcal"
    ] == pytest.approx(100)
    recipe, meta = recipe_input("Плов; 800; 200; 1200; 60; 50; 100; 4")
    assert recipe.actual().kcal == 300
    assert meta["cooked_yield"] == 800 and meta["servings"] == 4
    assert meta["nutrition_total"]["kcal"] == 1200
    assert gtin("4006381333931") == "4006381333931"
    assert gtin("4006381333930") is None


@pytest.mark.parametrize("value,eligible", [(999, True), (1000, True), (0, False)])
def test_completeness_is_independent_of_target(value, eligible):
    assert DailyFact(1, value, bool(value), None, 2000, None).eligible is eligible
    assert DailyFact(1, 0, False, "complete", 2000, None).eligible
    assert not DailyFact(1, 2000, True, "incomplete", 2000, None).eligible
    assert DailyFact(1, 999, True, None, None, None).eligible


@pytest.mark.parametrize("sign, difference", list(product((-1, 1), (100, 350))))
def test_estimate_thresholds(sign, difference):
    _, a = step_estimate(2400, 2400, 2400 + sign * 2 * difference, 28)
    assert a == (2400 if difference == 100 else 2400 + sign * 200)


def fixture_facts(food_gaps=(), weight_days=range(0, 28, 2)):
    return [
        DailyFact(
            i,
            2700 if i not in food_gaps else 0,
            i not in food_gaps,
            None,
            2400,
            76 if i in weight_days else None,
        )
        for i in range(28)
    ]


def test_window_coverage_and_checkpoint_reference():
    result = evaluate_window(fixture_facts((1, 4, 10, 12, 20)), 2400, 2400)
    assert result["n"] == 23
    assert result["s"] == pytest.approx(2523.2142857)
    assert result["estimate"] == pytest.approx(2523.2142857)
    for facts in (
        fixture_facts((1, 4, 10, 12, 20, 24)),
        fixture_facts(range(4)),
        fixture_facts(weight_days=range(0, 26, 2)),
        fixture_facts(weight_days=range(5, 22)),
    ):
        assert "reason" in evaluate_window(facts, 2400, 2400)
