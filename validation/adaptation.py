"""Compare estimators and the resulting proposals on the same truthful synthetic diaries."""

import json
from dataclasses import asdict, dataclass
from datetime import date
from itertools import pairwise
from math import pi, sin
from random import Random
from statistics import linear_regression, mean, median

from nutrium.domain import (
    FIRST_OBSERVATION_DAYS,
    NEW_WEIGHTS,
    OBSERVATION_CADENCE,
    OBSERVATION_WINDOW,
    TREND_DENSITIES,
    DailyFact,
    ProfileData,
    estimate_expenditure,
)
from nutrium.policy import PROPOSAL_DEADBAND, PROPOSAL_STEP, expenditure_limits, plan_target
from validation.baseline import complete_intervals_v2

TODAY = date(2026, 11, 28)
DAYS = 98


@dataclass(frozen=True)
class Scenario:
    name: str
    goal: str = "maintain"
    mass: float = 75
    height: float = 178
    expenditure: int = 2500
    prior_error: int = 0
    change: int = 0
    change_day: int = 42
    weighs: int = 6
    gaps: tuple[int, ...] = ()
    incomplete: tuple[int, ...] = ()
    water: float = 0.3
    outliers: bool = False
    shifts: bool = False
    low_days: bool = False
    tissue_density: tuple[int, ...] = (4850, 6040, 7800, 8840)


SCENARIOS = [
    Scenario("maintenance"),
    Scenario("maintenance_water", water=0.85, weighs=5),
    Scenario("loss_leaner_high_prior", goal="lose", mass=66, expenditure=2250, prior_error=560),
    Scenario(
        "loss_higher_bmi",
        goal="lose",
        mass=103,
        height=177,
        expenditure=2900,
        prior_error=430,
        tissue_density=(6000, 7400, 8840, 9250),
    ),
    Scenario("gain_low_prior", goal="gain", mass=72, expenditure=2750, prior_error=-500),
    Scenario("activity_increase", change=350),
    Scenario("activity_decrease_water", goal="lose", change=-330, water=0.55, weighs=4),
    Scenario("four_weights_per_week", goal="lose", prior_error=400, weighs=4),
    Scenario("two_weights_per_week", prior_error=400, weighs=2),
    Scenario("missing_and_incomplete", change=350, gaps=(31, 49, 65), incomplete=(39, 56)),
    Scenario("known_block_gap", gaps=tuple(range(19, 36)), prior_error=450),
    Scenario("short_long_days_and_outliers", shifts=True, outliers=True, prior_error=400),
    Scenario("honest_low_intake_days", low_days=True, prior_error=350),
]


def simulate(spec, seed):
    rng = Random(seed)
    intervals = {12: 23 / 24, 28: 25 / 24, 46: 0.5, 47: 1.5}
    tissue = (DAYS + 7) * [0.0]
    tissue[0] = spec.mass
    time, drift = 0, 0.0
    phase = rng.random() * 2 * pi
    for i in range(DAYS):
        duration = intervals.get(i, 1) if spec.shifts else 1
        if i % 7 == 0:
            weekdays = set(rng.sample(range(7), spec.weighs))
        true = spec.expenditure + (spec.change if i >= spec.change_day else 0)
        intake = spec.expenditure * {"maintain": 1, "lose": 0.88, "gain": 1.05}[spec.goal]
        if spec.low_days:
            # These are true intakes, with alternating planned low and higher days.
            intake += -1500 if i % 7 == 0 else 250
        intake = (intake + rng.uniform(-170, 170)) * duration
        drift = 0.72 * drift + rng.gauss(0, 0.16)
        water = spec.water * (sin(time * 2 * pi / 27 + phase) + 0.4 * sin(time * 2 * pi / 6))
        if i in range(20, 26):
            water += spec.water * (6 - abs(i - 23)) / 6
        outlier = 4.5 if spec.outliers and i in (10, 40, 71) else 0
        observed = round(tissue[i] + water + drift + outlier, 2) if i % 7 in weekdays else None
        status = "incomplete" if i in spec.incomplete else None
        recorded = 0 if i in spec.gaps else (intake / 3 if status else intake)
        yield (
            DailyFact(
                time, recorded, i not in spec.gaps, status, spec.expenditure, observed, duration
            ),
            true,
        )
        density = spec.tissue_density[(i // 28) % len(spec.tissue_density)]
        tissue[i + 1] = tissue[i] + (intake - true * duration) / density
        time += duration


def simple_estimate(facts, bounds):
    """One contiguous window, average logged intake and ordinary weight-on-time slope."""
    usable = [i for i, day in enumerate(facts) if day.weight is not None]
    if len(usable) < 18:
        return {}
    start, end = usable[0], usable[-1]
    span = facts[end].number - facts[start].number
    if span < 23 or not all(day.eligible for day in facts[start:end]):
        return {}
    weights = [facts[i] for i in usable]
    slope = linear_regression(
        [day.number for day in weights], [day.weight for day in weights]
    ).slope
    observation = sum(day.kcal for day in facts[start:end]) / span - TREND_DENSITIES[1] * slope
    return {"estimate": observation} if bounds[0] <= observation <= bounds[1] else {}


def replay(spec, seed, method, *, proposal_step=PROPOSAL_STEP):
    series = list(simulate(spec, seed))
    prior = current = spec.expenditure + spec.prior_error
    profile = ProfileData(
        age_years=36,
        age_as_of=TODAY,
        sex="male",
        height=spec.height,
        weight=spec.mass,
        activity="low",
        goal=spec.goal,
        training_kind="strength",
    )
    bounds = expenditure_limits(profile, TODAY)

    def planned(estimate, step_from=None):
        return plan_target(
            profile,
            TODAY,
            synthetic=True,
            maintenance=estimate,
            step_from=step_from,
            proposal_step=proposal_step,
        )

    target = planned(prior)[0].kcal
    errors, target_errors, correction_times = [], [], []
    first_target_match = None
    target_anchor = spec.change_day if spec.change else FIRST_OBSERVATION_DAYS
    abstentions = 0
    false_offers = offers = 0
    first_estimate = None
    previous_used_weight = None
    directions = []
    regular_steps, exceptional_steps = [], []
    planned_overshoots, reference_overshoots = 0, []
    for stop in range(FIRST_OBSERVATION_DAYS, DAYS + 1, OBSERVATION_CADENCE):
        truth = series[stop - 1][1]
        ideal = planned(truth)[0].kcal
        limit = OBSERVATION_WINDOW if method not in ("previous", "matched_28") else 28
        facts = [fact for fact, _ in series[max(0, stop - limit) : stop]]
        if method == "previous":
            result = complete_intervals_v2(facts, prior=prior, current=current)
        elif method == "simple":
            result = simple_estimate(facts, bounds)
        elif (
            previous_used_weight is not None
            and sum(day.valid_weight and day.number > previous_used_weight for day in facts)
            < NEW_WEIGHTS
        ):
            result = {}
        else:
            result = estimate_expenditure(facts, prior=prior, current=current, bounds=bounds)
        if "estimate" not in result:
            abstentions += 1
        else:
            current = result["estimate"]
            if method.startswith("matched"):
                previous_used_weight = result["last_weight"]
            if first_estimate is None:
                first_estimate = stop
            calculated = planned(current)[0].kcal
            proposed, details = planned(current, target)
            proposal = proposed.kcal
            sign = 1 if proposal > target else -1
            supported = all(
                (planned(result.get(key, current))[0].kcal - target) * sign >= PROPOSAL_DEADBAND
                for key in ("estimate_low", "estimate_high")
            )
            if abs(proposal - target) >= PROPOSAL_DEADBAND and supported:
                offers += 1
                false_offers += (ideal - target) * sign < PROPOSAL_DEADBAND
                directions.append(sign)
                steps = exceptional_steps if details["transition"] else regular_steps
                steps.append(abs(proposal - target))
                planned_overshoots += (
                    not min(calculated, target) <= proposal <= max(calculated, target)
                )
                if (ideal - target) * sign > 0 and (proposal - ideal) * sign > 0:
                    reference_overshoots.append(abs(proposal - ideal))
                target = proposal  # Same assumed acceptance by the user for each algorithm.
        errors.append(abs(current - truth))
        target_errors.append(abs(target - ideal))
        if (
            first_target_match is None
            and stop >= target_anchor
            and (not spec.change or stop > target_anchor)
            and abs(target - ideal) < PROPOSAL_DEADBAND
        ):
            first_target_match = stop - target_anchor
        if stop > spec.change_day and abs(current - truth) <= 150:
            correction_times.append(stop - spec.change_day)
    return {
        "mae": mean(errors),
        "final": errors[-1],
        "offers": offers,
        "false_offers": false_offers,
        "abstentions": abstentions,
        "first_estimate": first_estimate,
        "response": correction_times[0] if correction_times else None,
        "target_mae": mean(target_errors),
        "target_final_error": target_errors[-1],
        "target_response_days": first_target_match,
        "target_reversals": sum(before != after for before, after in pairwise(directions)),
        "target_total_adjustment": sum(regular_steps) + sum(exceptional_steps),
        "largest_regular_step": max(regular_steps, default=0),
        "largest_exceptional_step": max(exceptional_steps, default=0),
        "exceptional_offers": len(exceptional_steps),
        "calculated_target_overshoots": planned_overshoots,
        "reference_target_overshoots": len(reference_overshoots),
        "largest_reference_overshoot": max(reference_overshoots, default=0),
    }


def compare(seeds=40, seed_start=1103, *, proposal_step=PROPOSAL_STEP):
    comparisons = []
    timings = ("response", "first_estimate", "target_response_days")
    counts = (
        "offers",
        "false_offers",
        "abstentions",
        "target_reversals",
        "exceptional_offers",
        "calculated_target_overshoots",
        "reference_target_overshoots",
    )
    for spec in SCENARIOS:
        row = {"scenario": asdict(spec), "seeds": seeds, "methods": {}}
        for method in ("previous", "simple", "matched_28", "matched_35"):
            runs = [
                replay(spec, seed + seed_start, method, proposal_step=proposal_step)
                for seed in range(seeds)
            ]
            summary = {}
            for key in runs[0]:
                values = [run[key] for run in runs if run[key] is not None]
                aggregate = (
                    median if key in timings else max if key.startswith("largest_") else mean
                )
                summary[key] = (
                    round(aggregate(values), 3 if key in counts else 1) if values else None
                )
                if key in timings:
                    summary[key + "_runs"] = len(values)
            row["methods"][method] = summary
        comparisons.append(row)
    return comparisons


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=40)
    parser.add_argument("--seed-start", type=int, default=1103)
    parser.add_argument("--compare-step-limits", action="store_true")
    args = parser.parse_args()
    if args.compare_step_limits:
        result = {
            "seed_start": args.seed_start,
            "seeds_per_scenario": args.seeds,
            "step_limits_kcal": {
                limit: compare(args.seeds, args.seed_start, proposal_step=limit)
                for limit in (150, PROPOSAL_STEP)
            },
        }
    else:
        result = compare(args.seeds, args.seed_start)
    print(json.dumps(result, indent=2))
