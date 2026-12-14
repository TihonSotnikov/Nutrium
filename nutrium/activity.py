"""Versioned, deterministic questionnaire-to-DRI classification.

The PAL proxy is an engineering approximation, not measured PAL.
See docs/activity-classification.md for provenance and sensitivity results.
"""

from fractions import Fraction
from typing import Literal

Routine = Literal["seated_short", "seated_mobile", "on_feet", "demanding_work"]
Training = Literal["none", "non_resistance", "resistance"]
Duration = Literal["none", "under_2", "2_to_5", "5_to_10", "over_10"]

VERSION = "pal-proxy-v1"
ANCHORS = {
    "seated_short": Fraction("1.40"),
    "seated_mobile": Fraction("1.60"),
    "on_feet": Fraction("1.75"),
    "demanding_work": Fraction("2.05"),
}
HOURS = {
    "none": Fraction(0),
    "under_2": Fraction(1),
    "2_to_5": Fraction("3.5"),
    "5_to_10": Fraction("7.5"),
    "over_10": Fraction(12),
}
CATEGORIES = ("inactive", "low", "active", "very")
ADULT_CUTS = tuple(map(Fraction, ("1.53", "1.68", "1.85")))
YOUTH_CUTS = tuple(map(Fraction, ("1.56", "1.73", "1.92")))


def validate_answers(routine: Routine, training: Training, duration: Duration):
    if (
        routine not in ANCHORS
        or training not in ("none", "non_resistance", "resistance")
        or duration not in HOURS
        or (training == "none") != (duration == "none")
    ):
        raise ValueError("Проверьте ответы о повседневной активности и тренировках.")


def classify(routine: Routine, training: Training, duration: Duration, age: int) -> str:
    validate_answers(routine, training, duration)
    if not 14 <= age <= 120:
        raise ValueError("Проверьте ответы о повседневной активности и тренировках.")
    proxy = ANCHORS[routine] + Fraction("0.20") * HOURS[duration] / 7
    cuts = YOUTH_CUTS if age < 19 else ADULT_CUTS
    return CATEGORIES[sum(proxy >= cut for cut in cuts)]
