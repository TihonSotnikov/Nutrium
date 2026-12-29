"""Frontend-independent pilot nutrition policy.

Published EER and macro reference ranges are documented in docs/methodology.md.
The energy envelope and weight-change strategies are conservative product heuristics.
"""

from dataclasses import dataclass
from datetime import date
from math import ceil, floor, isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nutrium.activity import VERSION as ACTIVITY_VERSION
from nutrium.activity import validate_answers
from nutrium.domain import (
    METRICS,
    TARGET_STORAGE_MAX,
    ProfileData,
    RuleError,
    Target,
    eer,
    rounded,
)

TARGET_POLICY_VERSION = "dri-pilot-v3.3"
PROPOSAL_STEP = 350
PROPOSAL_DEADBAND = 100
MACRO_ROUNDING_KCAL = 4
ENERGY_INCREMENT = 25
AGE_COPY = "Nutrium доступен с 14 лет. Если вы ошиблись, проверьте дату рождения."
TRACKER_COPY = "Чтобы пользоваться Nutrium, проверьте и подтвердите профиль."
SCOPE_VERSION = 1


def profile_mode(profile: ProfileData | None, today: date, *, synthetic: bool) -> str:
    if not profile:
        return "tracker"
    return profile.mode(today)


def validate_profile(profile: ProfileData, today: date):
    if profile.birth and not 0 <= profile.age(today) <= 120:
        raise RuleError("Проверьте дату рождения.")
    if profile.age_years is not None and (profile.age_as_of is None or profile.age_as_of > today):
        raise RuleError("Проверьте указанный возраст.")
    structured = (profile.everyday_routine, profile.training, profile.training_duration)
    if any(value is not None for value in structured):
        if not all(value is not None for value in structured):
            raise RuleError("Ответьте на вопросы об активности и тренировках.")
        try:
            validate_answers(*structured)
        except (ValueError, TypeError) as error:
            raise RuleError("Проверьте ответы о повседневной активности и тренировках.") from error
        if profile.activity_version not in (None, ACTIVITY_VERSION):
            raise RuleError("Обновите ответы об активности.")
    if profile.pace is not None and (not isfinite(profile.pace) or abs(profile.pace) > 10):
        raise RuleError("Проверьте указанный темп.")
    for kind, value in (
        ("height", profile.height),
        ("weight", profile.weight),
        ("weight", profile.goal_weight),
    ):
        if value is not None:
            validate_measurement(kind, value)
    try:
        ZoneInfo(profile.zone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise RuleError("Укажите город или часовой пояс.") from error


def validate_measurement(kind: str, value: float):
    bounds = {"weight": (2, 700), "height": (35, 275)}
    if kind not in bounds:
        raise RuleError("Проверьте число и единицу измерения.")
    low, high = bounds[kind]
    if not low <= value <= high:
        name, unit = ("вес", "кг") if kind == "weight" else ("рост", "см")
        raise RuleError(f"Укажите {name} от {low} до {high} {unit}.")


def resting_energy(profile: ProfileData, age: int) -> float:
    """Mifflin–St Jeor REE, an applicability guard for the adult branch."""
    return (
        10 * profile.weight
        + 6.25 * profile.height
        - 5 * age
        + (5 if profile.sex == "male" else -161)
    )


def reached(profile: ProfileData) -> bool:
    if profile.goal_weight is None or profile.weight is None:
        return False
    return (profile.goal == "lose" and profile.weight <= profile.goal_weight) or (
        profile.goal == "gain" and profile.weight >= profile.goal_weight
    )


def expenditure_limits(profile: ProfileData, today: date) -> tuple[float, float]:
    """Broad adult plausibility screen, independent of the starting PAL category."""
    ree = resting_energy(profile, profile.age(today))
    return 0.9 * ree, 2.5 * ree


@dataclass(frozen=True)
class Parameters:
    age: int
    base: float
    minimum: int
    maximum: int
    desired: int
    reference_mass: float
    min_protein: int
    clamped: bool

    def ranges(self, energy: int, *, manual: bool) -> dict[str, tuple[int, int]]:
        if manual:
            # Adult manual planning retains an adequacy floor and an energy budget.
            return {
                "protein": (self.min_protein, (energy + MACRO_ROUNDING_KCAL) // 4),
                "fat": (ceil(15 * energy / 900), (energy + MACRO_ROUNDING_KCAL) // 9),
                "carbs": (0, (energy + MACRO_ROUNDING_KCAL) // 4),
            }
        fat_share = 25 if self.age <= 18 else 20
        protein_share = 30 if self.age <= 18 else 35
        return {
            "protein": (
                max(self.min_protein, ceil(energy / 40)),
                floor(protein_share * energy / 400),
            ),
            "fat": (ceil(fat_share * energy / 900), floor(35 * energy / 900)),
            "carbs": (ceil(45 * energy / 400), floor(65 * energy / 400)),
        }


def parameters(
    profile: ProfileData,
    today: date,
    *,
    maintenance: float | None,
    synthetic: bool,
    allow_reached: bool,
    manual_energy: bool = False,
    existing: bool = False,
) -> Parameters:
    validate_profile(profile, today)
    age = profile.age(today)
    if profile_mode(profile, today, synthetic=synthetic) == "tracker":
        raise RuleError(TRACKER_COPY)
    initial = eer(profile, today)
    if not initial:
        raise RuleError("Для расчёта цели нужны возраст, пол, рост, вес и активность.")
    if not (100 <= profile.height <= 250 and 25 <= profile.weight <= 350):
        raise RuleError("Проверьте рост и вес. Для этих значений расчёт недоступен.")
    height_m2 = (profile.height / 100) ** 2
    bmi = profile.weight / height_m2
    goal = profile.goal
    if age >= 19 and (
        not 18.5 <= bmi <= 40 or (goal == "lose" and bmi < 20) or (goal == "gain" and bmi >= 30)
    ):
        raise RuleError("По текущим данным подбор этой цели недоступен.")
    if profile.goal_weight is not None:
        goal_bmi = profile.goal_weight / height_m2
        if goal == "maintain" or not 20 <= goal_bmi <= (30 if goal == "gain" else 40):
            raise RuleError("Проверьте желаемый вес для этой цели.")
        if reached(profile) and not allow_reached and not manual_energy:
            if profile.goal_weight == profile.weight:
                raise RuleError("Этот вес уже достигнут. Можно выбрать поддержание.")
            direction = "ниже" if goal == "lose" else "выше"
            raise RuleError(f"Для этой цели желаемый вес должен быть {direction} текущего.")
    base = initial[0] if maintenance is None else maintenance
    if not isfinite(base) or base <= 0:
        raise RuleError("Оценка энергозатрат недоступна.")
    if age >= 19 and not existing and not manual_energy and maintenance is not None:
        lower, upper = expenditure_limits(profile, today)
        if not lower <= base <= upper:
            raise RuleError("Оценка по записям выходит за пределы применимости расчёта.")
    minimum, maximum = 1201, TARGET_STORAGE_MAX
    if age >= 19:
        minimum = max(minimum, ceil(0.75 * resting_energy(profile, age)))
    # A BMI-based cap is a proxy for sports preferences when lean mass is unknown.
    reference_mass = min(profile.weight, 30 * height_m2) if age >= 19 else profile.weight
    # Default and explicit pace both remain inside the same pilot adjustment envelope.
    deficit = min(0.10 * base, 400)
    surplus = min(0.05 * base, 250)
    offset = {"lose": -deficit, "gain": surplus, "maintain": 0}[goal]
    if profile.pace is not None:
        pace = profile.pace
        if not (
            (goal == "lose" and pace < 0)
            or (goal == "gain" and pace > 0)
            or (goal == "maintain" and pace == 0)
        ):
            raise RuleError("Темп должен соответствовать выбранной цели по весу.")
        offset = min(surplus, max(-deficit, 7700 * pace / 7))
    if not (existing or manual_energy):
        if goal == "lose":
            minimum = max(minimum, ceil(base - deficit))
            maximum = min(maximum, ceil(base) - 1)
        elif goal == "gain":
            minimum = max(minimum, floor(base) + 1)
            maximum = min(maximum, floor(base + surplus))
        else:
            minimum = max(minimum, ceil(base - ENERGY_INCREMENT))
            maximum = min(maximum, floor(base + ENERGY_INCREMENT))
    if minimum > maximum:
        raise RuleError(
            "С учётом оценки расхода энергии не удалось подобрать калорийность для этой цели по весу."
        )
    unrounded = min(TARGET_STORAGE_MAX + ENERGY_INCREMENT, base + offset)
    desired = min(maximum, max(minimum, rounded(unrounded / ENERGY_INCREMENT) * ENERGY_INCREMENT))
    return Parameters(
        age,
        base,
        minimum,
        maximum,
        desired,
        reference_mass,
        ceil((0.85 if age <= 18 else 0.8) * profile.weight),
        not minimum - 1 < base + offset < maximum + 1
        or (profile.pace is not None and offset != 7700 * profile.pace / 7),
    )


def preferred_protein(profile: ProfileData, p: Parameters, energy: int, *, manual=False) -> float:
    if p.age <= 18:
        return max(energy * 0.15 / 4, 1.5 * profile.weight if profile.has_training else 0)
    deficit = energy < p.base - ENERGY_INCREMENT if manual else profile.goal == "lose"
    if profile.resistance_training:
        multiplier = 2.2 if deficit else 2.0
    elif profile.has_training:
        multiplier = 1.6
    else:
        multiplier = 1.2
    return rounded(multiplier * p.reference_mass)


def macro_energy(values) -> int:
    return 4 * values["protein"] + 9 * values["fat"] + 4 * values["carbs"]


MACRO_NAMES = {"protein": "белка", "fat": "жиров", "carbs": "углеводов"}


def fat_candidates(energy, preferred, ranges, fat):
    low_p, high_p = ranges["protein"]
    low_f, high_f = ranges["fat"]
    low_c, high_c = ranges["carbs"]
    if high_f - low_f <= 256:
        return range(low_f, high_f + 1)
    preferred = min(high_p, max(low_p, rounded(preferred)))
    candidates = set()
    # Within each residue class, adding 4 g of fat reduces the rounded P+C sum
    # by 9 g. Energy error is constant inside the feasible sum interval and
    # monotone outside it. Protein error changes monotonically on either side
    # of the interval that admits the preferred protein. Check their boundaries
    # and the fat preference, where the last tie-break is minimized.
    pivots = (
        low_f,
        high_f,
        fat,
        *(
            (energy - 4 * total) / 9
            for total in (
                low_p + low_c,
                high_p + high_c,
                preferred + low_c,
                preferred + high_c,
                preferred - 1 + low_c,
                preferred - 1 + high_c,
            )
        ),
    )
    for remainder in range(4):
        for pivot in pivots:
            index = floor((pivot - remainder) / 4)
            candidates.update(4 * k + remainder for k in range(index - 1, index + 3))
    return sorted(f for f in candidates if low_f <= f <= high_f)


def choose_macros(energy: int, protein: float, p: Parameters, pins: dict[str, int]) -> Target:
    ranges = p.ranges(energy, manual=bool(pins))
    for key, (low, high) in ranges.items():
        if key in pins:
            if not low <= pins[key] <= high:
                raise RuleError(
                    f"При {energy} ккал цель для {MACRO_NAMES[key]} — от {low} до {high} г."
                )
            ranges[key] = (pins[key], pins[key])
    low_p, high_p = ranges["protein"]
    low_f, high_f = ranges["fat"]
    low_c, high_c = ranges["carbs"]
    fat = energy * (0.30 if p.age <= 18 else 0.25) / 9
    best = None
    for f in fat_candidates(energy, protein, ranges, fat):
        rest = energy - 9 * f
        # P and C use the same coefficient. For each F choose their feasible integer sum.
        totals = range(
            max(low_p + low_c, ceil((rest - MACRO_ROUNDING_KCAL) / 4)),
            min(high_p + high_c, floor((rest + MACRO_ROUNDING_KCAL) / 4)) + 1,
        )
        for total in totals:
            low = max(low_p, total - high_c)
            high = min(high_p, total - low_c)
            g = min(high, max(low, rounded(protein)))
            deviation = abs(rest - 4 * total)
            rank = (
                (deviation, abs(g - protein), abs(f - fat))
                if p.age <= 18
                else (abs(g - protein), deviation, abs(f - fat))
            )
            if best is None or rank < best[0]:
                best = rank, (g, f, total - g)
    if best is None:
        if all(key in pins for key in MACRO_NAMES):
            raise RuleError(
                f"Указанные белки, жиры и углеводы дают {macro_energy(pins)} ккал, а цель — {energy} ккал."
            )
        required = 4 * low_p + 9 * low_f + 4 * low_c
        maximum = 4 * high_p + 9 * high_f + 4 * high_c
        if required > energy + MACRO_ROUNDING_KCAL:
            raise RuleError(f"С заданными значениями нужно не меньше {required} ккал.")
        if maximum < energy - MACRO_ROUNDING_KCAL:
            raise RuleError(f"С заданными значениями можно набрать не больше {maximum} ккал.")
        raise RuleError(
            "При заданных граммах белков, жиров и углеводов не получается набрать выбранное число калорий."
        )
    return Target(kcal=energy, protein=best[1][0], fat=best[1][1], carbs=best[1][2])


def plan_target(
    profile: ProfileData,
    today: date,
    *,
    maintenance: float | None = None,
    pins: dict[str, int] | None = None,
    synthetic: bool,
    step_from: int | None = None,
    proposal_step: int = PROPOSAL_STEP,
    allow_reached: bool = False,
) -> tuple[Target, dict]:
    pins = pins or {}
    if set(pins) - set(METRICS) or any(
        type(value) is not int or value < (1 if key == "kcal" else 0) for key, value in pins.items()
    ):
        raise RuleError(
            "Укажите целые числа. Калорий должно быть больше нуля, а граммов белков, жиров и углеводов — не меньше нуля."
        )
    if any(value > TARGET_STORAGE_MAX for value in pins.values()):
        raise RuleError("Значения слишком велики для сохранения целей питания.")
    p = parameters(
        profile,
        today,
        maintenance=maintenance,
        synthetic=synthetic,
        allow_reached=allow_reached,
        manual_energy="kcal" in pins,
    )
    low, high = p.minimum, p.maximum
    transition = False
    if step_from is not None and "kcal" not in pins:
        step_low, step_high = (
            max(low, step_from - proposal_step),
            min(high, step_from + proposal_step),
        )
        if step_low <= step_high:
            low, high = step_low, step_high
        else:
            # Only a disjoint interval permits a larger move, to its nearest valid value.
            transition = True
    preferred = min(high, max(low, step_from if transition else p.desired))
    energy = pins.get("kcal", preferred)
    if "kcal" not in pins and all(key in pins for key in MACRO_NAMES):
        energy = macro_energy(pins)
    if not low <= energy <= high:
        if energy > TARGET_STORAGE_MAX:
            raise RuleError("Значения слишком велики для сохранения целей питания.")
        if high == TARGET_STORAGE_MAX:
            raise RuleError(f"Цель по калориям должна быть не меньше {low} ккал в день.")
        raise RuleError(
            f"Указанные значения дают {energy} ккал. "
            f"Укажите цель по калориям от {low} до {high} ккал в день."
        )
    alternatives = [energy]
    if 0 < len(pins) < len(MACRO_NAMES) and "kcal" not in pins:
        alternatives = sorted(range(low, high + 1), key=lambda value: abs(value - energy))
    error = None
    for option in alternatives:
        try:
            protein = preferred_protein(profile, p, option, manual="kcal" in pins)
            target = choose_macros(option, protein, p, pins)
        except RuleError as conflict:
            if error is None:
                error = conflict
        else:
            return target, {
                "requested_kcal": preferred if "kcal" not in pins else energy,
                "maintenance": p.base,
                "observed_maintenance": maintenance,
                "distribution": [
                    key
                    for key, (min_value, max_value) in p.ranges(option, manual=False).items()
                    if not min_value <= getattr(target, key) <= max_value
                ]
                if pins
                else [],
                "protein_adjusted": p.age >= 19
                and "protein" not in pins
                and target.protein != protein,
                "clamped": p.clamped,
                "transition": transition,
            }
    if len(alternatives) > 1:
        raise RuleError(f"{error} Допустимая калорийность — {low}–{high} ккал в день.")
    raise error


def validate_target(
    profile: ProfileData,
    today: date,
    target: Target,
    pins: dict[str, int],
    *,
    synthetic: bool,
    maintenance: float | None = None,
    allow_reached: bool = False,
    existing: bool = False,
):
    """Validate activation, or check whether a committed target remains usable."""
    p = parameters(
        profile,
        today,
        maintenance=maintenance,
        synthetic=synthetic,
        allow_reached=allow_reached,
        manual_energy="kcal" in pins,
        existing=existing,
    )
    if any(key not in METRICS or getattr(target, key) != value for key, value in pins.items()):
        raise RuleError("Цели питания должны учитывать значения, заданные вручную.")
    if not existing and abs(target.kcal - macro_energy(target.model_dump())) > MACRO_ROUNDING_KCAL:
        raise RuleError(
            "Цель по калориям не совпадает с суммой калорий из белков, жиров и углеводов."
        )
    if not p.minimum <= target.kcal <= p.maximum or any(
        not low <= getattr(target, key) <= high
        for key, (low, high) in p.ranges(target.kcal, manual=bool(pins)).items()
    ):
        raise RuleError(
            "Эти цели питания выходят за допустимые пределы для вашего профиля и цели по весу."
        )
