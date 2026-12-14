"""Pure diary, nutrition, and estimation rules."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from math import isfinite
from statistics import median, quantiles
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nutrium.activity import Duration, Routine, Training, classify

Activity = Literal["inactive", "low", "active", "very"]
Movement = Literal["mostly_sitting", "on_feet", "physical_work"]
Effort = Literal["light", "moderate", "vigorous"]
TrainingKind = Literal["strength", "running", "cycling", "swimming", "endurance", "mixed", "other"]
Sex = Literal["male", "female"]
Goal = Literal["maintain", "lose", "gain"]
Unit = Literal["g", "ml", "serving"]
Mode = Literal["standard", "tracker"]
EER_VERSION = "dri-energy-2023"
ADULT_METHOD = "matched-trend-v4-completeness"
OBSERVATION_WINDOW = 35
FIRST_OBSERVATION_DAYS = 28
OBSERVATION_CADENCE = 7
NEW_WEIGHTS = 4
TREND_DENSITIES = (4500, 7500, 9500)
METRICS = ("kcal", "protein", "fat", "carbs")
ACTIVITIES = ("inactive", "low", "active", "very")
TARGET_ENERGY_TOLERANCE = 15
# PostgreSQL INTEGER also stores the intermediate macro-energy sum in its check.
TARGET_STORAGE_MAX = 2**31 - 1 - TARGET_ENERGY_TOLERANCE
Risk = Literal["pregnancy", "lactation", "eating_disorder", "other"]


class RuleError(ValueError):
    """Validation error with a Russian message suitable for the chat."""


def rounded(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def local_instant(day: date, at: time, zone: str) -> datetime:
    """Choose the first occurrence, or advance to the first existing minute."""
    wall = datetime.combine(day, at)
    tz = ZoneInfo(zone)
    while True:
        instant = wall.replace(tzinfo=tz, fold=0).astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == wall:
            return instant
        wall += timedelta(minutes=1)


def boundary(day: date, minute: int, zone: str) -> datetime:
    return local_instant(day, time(*divmod(minute, 60)), zone)


def diary_label(now: datetime, minute: int, zone: str) -> date:
    day = now.astimezone(ZoneInfo(zone)).date()
    return day if now >= boundary(day, minute, zone) else day - timedelta(days=1)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Nutrition(StrictModel):
    kcal: float = Field(ge=0, le=1_000_000)
    protein: float = Field(ge=0, le=1_000_000)
    fat: float = Field(ge=0, le=1_000_000)
    carbs: float = Field(ge=0, le=1_000_000)

    def scaled(self, factor: float) -> "Nutrition":
        return Nutrition(**{key: value * factor for key, value in self.model_dump().items()})

    @classmethod
    def total(cls, values: list["Nutrition"]) -> "Nutrition":
        return cls.model_construct(**{key: sum(getattr(v, key) for v in values) for key in METRICS})


class FlatFood(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0, le=100_000)
    unit: Unit
    basis_amount: float = Field(gt=0, le=100_000)
    basis_unit: Unit
    basis: Nutrition
    item_count: int | None = Field(default=None, gt=0, le=1000)
    serving_mass: float | None = Field(default=None, gt=0, le=100_000)
    density: float | None = Field(default=None, gt=0, le=1000)

    @model_validator(mode="after")
    def check_portion(self) -> "Food":
        if not self.name.strip():
            raise RuleError("Укажите название блюда.")
        self.actual()
        return self

    def quantity_in_basis(self) -> float:
        if self.unit == self.basis_unit:
            return self.amount
        # Convert through mass only when the necessary conversion is known.
        factors = {"g": 1.0, "ml": self.density, "serving": self.serving_mass}
        source, destination = factors[self.unit], factors[self.basis_unit]
        if source is None or destination is None:
            raise RuleError("Укажите количество в исходной единице или подтвердите перевод.")
        return self.amount * source / destination

    def actual(self) -> Nutrition:
        return self.basis.scaled(self.quantity_in_basis() / self.basis_amount)

    def canonical_basis(self) -> "FlatFood":
        """Normalize a known mass or volume basis without rounding or changing totals.

        Legacy serving-only values remain usable until a serving mass is supplied.
        """
        unit = self.basis_unit
        amount = self.basis_amount
        if unit == "serving" and self.serving_mass:
            unit, amount = "g", amount * self.serving_mass
        elif unit == "ml" and self.unit != "ml" and self.density:
            unit, amount = "g", amount * self.density
        if unit == "serving" or (unit == self.basis_unit and amount == 100):
            return self
        return self.change(
            basis_unit=unit,
            basis_amount=100,
            basis=Nutrition(
                **{key: value * 100 / amount for key, value in self.basis.model_dump().items()}
            ),
        )

    def change(self, **updates) -> "Food":
        return Food.model_validate({**self.model_dump(), **updates})

    def correct(self, values: dict[str, float]) -> "Food":
        return self.change(
            basis=Nutrition(**{**self.actual().model_dump(), **values}),
            basis_amount=self.amount,
            basis_unit=self.unit,
        )

    def snapshot(self) -> dict:
        return {**self.model_dump(), "actual": self.actual().model_dump()}

    @classmethod
    def from_snapshot(cls, value: dict) -> "Food":
        return cls.model_validate({key: value[key] for key in cls.model_fields if key in value})


class Food(FlatFood):
    # Legacy bot data remains readable; Mini App provider schemas use FlatFood.
    ingredients: list["Food"] = Field(default_factory=list, max_length=30)


class ProfileData(StrictModel):
    birth: date | None = None
    age_years: int | None = Field(default=None, ge=0, le=120)
    age_as_of: date | None = None
    sex: Sex | None = None
    height: float | None = Field(default=None, gt=0, le=300)
    weight: float | None = Field(default=None, gt=0, le=1000)
    activity: Activity | None = None
    activity_source: Literal["chosen", "inferred"] | None = None
    everyday_routine: Routine | None = None
    training: Training | None = None
    training_duration: Duration | None = None
    activity_version: str | None = None
    daily_movement: Movement | None = None
    daily_steps: int | None = Field(default=None, ge=0, le=100_000)
    walking_minutes_week: int | None = Field(default=None, ge=0, le=7 * 24 * 60)
    walking_intensity: Effort | None = None
    strength: bool | None = None
    strength_sessions: int | None = Field(default=None, ge=0, le=21)
    endurance: bool | None = None
    training_kind: TrainingKind | None = None
    training_label: str | None = Field(default=None, max_length=80)
    training_sessions: int | None = Field(default=None, ge=0, le=21)
    training_minutes: int | None = Field(default=None, gt=0, le=600)
    training_intensity: Effort | None = None
    activity_summary: str | None = Field(default=None, max_length=400)
    goal: Goal = "maintain"
    pace: float | None = None
    goal_weight: float | None = Field(default=None, gt=0, le=1000)
    goal_months: int | None = Field(default=None, ge=1, le=24)
    risk: Risk | None = None
    circumstance_answer: Literal["yes", "no", "skip"] | None = None
    personalization: bool = True
    zone: str = "Europe/Moscow"
    boundary_minute: int = Field(default=240, ge=0, lt=1440)

    @property
    def resistance_training(self) -> bool:
        if self.training is not None:
            return self.training == "resistance"
        if self.training_sessions == 0 or self.strength_sessions == 0:
            return False
        return bool(self.strength_sessions or self.strength or self.training_kind == "strength")

    @property
    def has_training(self) -> bool:
        if self.training is not None:
            return self.training != "none"
        return bool(
            self.training_sessions != 0
            and (self.training_sessions or self.training_kind or self.endurance_training)
        )

    def classified_activity(self, today: date) -> Activity | None:
        age = self.age(today)
        if age is None or not 14 <= age <= 120:
            return None
        if self.everyday_routine is None:
            return self.activity
        return classify(
            self.everyday_routine, self.training, self.training_duration, age
        )

    @property
    def endurance_training(self) -> bool:
        if self.training_sessions == 0 or self.endurance is False:
            return False
        return self.endurance is True or self.training_kind in (
            "running",
            "cycling",
            "swimming",
            "endurance",
        )

    def age(self, today: date) -> int | None:
        if self.birth is None:
            if self.age_as_of is not None and self.age_as_of <= today:
                return self.age_years
            return None
        return (
            today.year
            - self.birth.year
            - ((today.month, today.day) < (self.birth.month, self.birth.day))
        )

    def mode(self, today: date) -> Mode:
        age = self.age(today)
        if (
            self.risk
            or self.circumstance_answer == "yes"
            or not self.personalization
            or age is None
            or not 14 <= age <= 120
        ):
            return "tracker"
        return "standard"


# Intercept, age, height, weight, and growth coefficients from Health Canada.
EER_ROWS = {
    ("14-18", "male"): (
        (-447.51, 3.68, 13.01, 13.15, 20),
        (19.12, 3.68, 8.62, 20.28, 20),
        (-388.19, 3.68, 12.66, 20.46, 20),
        (-671.75, 3.68, 15.38, 23.25, 20),
    ),
    ("14-18", "female"): (
        (55.59, -22.25, 8.43, 17.07, 20),
        (-297.54, -22.25, 12.77, 14.73, 20),
        (-189.55, -22.25, 11.74, 18.34, 20),
        (-709.59, -22.25, 18.22, 14.25, 20),
    ),
    ("19+", "male"): (
        (753.07, -10.83, 6.50, 14.10, 0),
        (581.47, -10.83, 8.30, 14.94, 0),
        (1004.82, -10.83, 6.52, 15.91, 0),
        (-517.88, -10.83, 15.61, 19.11, 0),
    ),
    ("19+", "female"): (
        (584.90, -7.01, 5.72, 11.71, 0),
        (575.77, -7.01, 6.60, 12.14, 0),
        (710.25, -7.01, 6.54, 12.34, 0),
        (511.83, -7.01, 9.07, 12.56, 0),
    ),
}


def eer(profile: ProfileData, today: date) -> tuple[float, str] | None:
    if profile.mode(today) == "tracker":
        return None
    activity = profile.classified_activity(today)
    if not all((profile.sex, activity, profile.height, profile.weight)):
        return None
    age = profile.age(today)
    if age is None:
        return None
    branch = "14-18" if age < 19 else "19+"
    row = EER_ROWS[branch, profile.sex][ACTIVITIES.index(activity)]
    intercept, a, h, w, growth = row
    return intercept + a * age + h * profile.height + w * profile.weight + growth, (
        f"{branch}:{profile.sex}:{activity}"
    )


class Target(StrictModel):
    kcal: int = Field(gt=0, le=TARGET_STORAGE_MAX)
    protein: int = Field(ge=0, le=(2**31 - 1) // 4)
    fat: int = Field(ge=0, le=(2**31 - 1) // 9)
    carbs: int = Field(ge=0, le=(2**31 - 1) // 4)

    @model_validator(mode="after")
    def consistent_energy(self) -> "Target":
        macro_energy = 4 * self.protein + 9 * self.fat + 4 * self.carbs
        if abs(self.kcal - macro_energy) > TARGET_ENERGY_TOLERANCE:
            raise RuleError(
                "Калории цели должны соответствовать энергии из белков, жиров и углеводов."
            )
        return self


@dataclass(frozen=True)
class DailyFact:
    number: float
    kcal: float
    has_food: bool
    status: str | None
    target: int | None
    weight: float | None
    duration: float = 1

    @property
    def valid_weight(self) -> bool:
        return self.weight is not None and isfinite(self.weight) and 25 <= self.weight <= 350

    @property
    def eligible(self) -> bool:
        return (
            isfinite(self.kcal)
            and self.kcal >= 0
            and self.status != "incomplete"
            and (
                self.status == "complete"
                or (self.has_food and self.kcal > 0 and not self.below_target(35))
            )
        )

    def below_target(self, percent: int) -> bool:
        return (
            self.target is not None
            and self.target > 0
            and Decimal(str(self.kcal)) * 100 < self.target * percent
        )


def estimate_expenditure(
    facts: list[DailyFact],
    *,
    prior: float,
    current: float,
    bounds: tuple[float, float] = (500, 6500),
) -> dict:
    """Recent average expenditure from long, complete intake/weight intervals."""
    segments, points = [], []
    energy = 0.0
    end = None
    for day in facts:
        if not isfinite(day.number) or not isfinite(day.duration) or day.duration <= 0:
            return {"reason": "Не удалось сопоставить границы суток дневника."}
        if end is not None and abs(day.number - end) > 1e-6:
            segments.append(points)
            points, energy = [], 0.0
        if day.valid_weight:
            points.append((day.number, day.weight, energy))
        if day.eligible:
            energy += day.kcal
        else:
            segments.append(points)
            points, energy = [], 0.0
        end = day.number + day.duration
    segments.append(points)
    result = {
        "n": sum(day.eligible for day in facts),
        "weight_days": sum(len(segment) for segment in segments),
        "input_s": prior,
        "input_a": current,
    }
    if not facts or end - facts[0].number < FIRST_OBSERVATION_DAYS - 2 / 24:
        return {
            **result,
            "reason": "Слишком рано для оценки по дневнику. Первый расчёт возможен через четыре недели, если достаточно записей о еде и весе.",
        }

    intervals = []
    paired_dates = set()
    covered_days = 0.0
    for segment in segments:
        # Remove only a pronounced isolated excursion with a prompt return.
        clean = []
        for i, (instant, weight, intake) in enumerate(segment):
            if 0 < i < len(segment) - 1:
                before, after = segment[i - 1], segment[i + 1]
                typical = (before[1] + after[1]) / 2
                if (
                    after[0] - before[0] <= 6
                    and abs(before[1] - after[1]) <= 0.015 * typical
                    and abs(weight - typical) > 0.03 * typical
                ):
                    continue
            clean.append((instant, weight, intake))
        minimum_span = max(10, (clean[-1][0] - clean[0][0]) / 2) if clean else 10
        used = set()
        for i, (begin, before, energy_before) in enumerate(clean):
            for stop, after, energy_after in clean[i + 1 :]:
                days = stop - begin
                if days < minimum_span:
                    continue
                intervals.append(((energy_after - energy_before) / days, (after - before) / days))
                used.update((begin, stop))
        if used:
            paired_dates.update(used)
            covered_days += max(used) - min(used)

    dates = sorted(paired_dates)
    if (
        len(dates) < 18
        or covered_days < 21
        or dates[-1] - dates[0] < 23
        or end - dates[-1] > 5
        or sum(time - dates[0] < 7 for time in dates) < 3
        or sum(dates[-1] - time < 7 for time in dates) < 3
    ):
        return {
            **result,
            "reason": "Для оценки пока мало взвешиваний за те недели, когда вы записывали питание.",
        }
    slope = median(slope for _, slope in intervals)
    typical_weight = median(weight for segment in segments for _, weight, _ in segment)
    estimates = [
        median(intake - density * slope for intake, slope in intervals)
        for density in TREND_DENSITIES
    ]
    observation = estimates[1]
    predictions = [intake - TREND_DENSITIES[1] * slope for intake, slope in intervals]
    q1, _, q3 = quantiles(predictions, method="inclusive")
    result.update(
        c=median(intake for intake, _ in intervals),
        v=slope,
        observation=observation,
        effective_days=round(covered_days, 2),
        pairs=len(intervals),
        used_weights=len(dates),
        last_weight=dates[-1],
    )
    if abs(slope) * 7 > 0.02 * typical_weight or any(
        not bounds[0] <= value <= bounds[1] for value in estimates
    ):
        return {
            **result,
            "reason": "Изменение веса или расчётный расход выходит за пределы метода.",
        }
    # Pair values overlap. This is a sensitivity margin, not a confidence interval.
    margin = max(50, (q3 - q1) / 2)
    lower, upper = min(estimates) - margin, max(estimates) + margin
    result.update(estimate_low=lower, estimate_high=upper, uncertainty=margin)
    if upper - lower > 600:
        return {
            **result,
            "reason": "По этим записям расход пока получается оценить слишком широко.",
        }
    return {**result, "estimate": observation}
