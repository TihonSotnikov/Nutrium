"""Questionnaire stages, extraction contract and review."""

from pydantic import Field

from nutrium.domain import (
    Activity,
    Effort,
    Goal,
    Movement,
    ProfileData,
    RuleError,
    Sex,
    StrictModel,
    TrainingKind,
)
from nutrium.policy import profile_mode


class ProfileExtraction(StrictModel):
    sex: Sex | None = None
    height: float | None = Field(default=None, gt=0, le=300)
    weight: float | None = Field(default=None, gt=0, le=1000)
    activity: Activity | None = None
    daily_movement: Movement | None = None
    daily_steps: int | None = Field(default=None, ge=0, le=100_000)
    walking_minutes_week: int | None = Field(default=None, ge=0, le=7 * 24 * 60)
    walking_intensity: Effort | None = None
    training_kind: TrainingKind | None = None
    training_label: str | None = Field(default=None, max_length=80)
    training_sessions: int | None = Field(default=None, ge=0, le=21)
    training_minutes: int | None = Field(default=None, gt=0, le=600)
    training_intensity: Effort | None = None
    activity_summary: str | None = Field(default=None, max_length=400)
    strength: bool | None = None
    strength_sessions: int | None = Field(default=None, ge=0, le=21)
    endurance: bool | None = None
    goal: Goal | None = None
    pace: float | None = None
    goal_weight: float | None = Field(default=None, gt=0, le=1000)
    zone: str | None = Field(default=None, max_length=80)
    question: str | None = Field(default=None, max_length=300)


def onboarding_groups(app, answers):
    known_age = bool(answers.get("birth") or answers.get("age_years"))
    fields = {key: value for key, value in answers.items() if key in ProfileData.model_fields}
    profile = ProfileData.model_validate(fields)
    if (
        known_age
        and profile_mode(profile, app.today, synthetic=app.settings.synthetic) == "tracker"
    ):
        return [("birth",), ("zone",), ("risk",)] if profile.risk else [("birth",), ("zone",)]
    return [
        ("birth", "sex"),
        ("height", "weight"),
        ("activity", "strength"),
        ("goal",),
        ("zone",),
        ("risk",),
    ]


def onboarding_step(app, answers):
    groups = onboarding_groups(app, answers)
    for i, fields in enumerate(groups, 1):
        if answers.get("_edit_field") in fields:
            return i, len(groups), answers["_edit_field"]
        for name in fields:
            if name == "birth":
                known = bool(answers.get("birth") or answers.get("age_years"))
            elif name == "strength":
                known = (
                    answers.get("_strength_resolved")
                    or answers.get("strength_sessions") is not None
                    or answers.get("strength") is not None
                    or answers.get("training_kind")
                    in ("strength", "running", "cycling", "swimming", "endurance")
                    or answers.get("training_sessions") == 0
                )
            else:
                known = name in answers
            if not known:
                return i, len(groups), name
    return len(groups), len(groups), "review"


def planned_profile(app):
    answers = app.account.questionnaire or {}
    profile = ProfileData.model_validate(
        {key: value for key, value in answers.items() if key in ProfileData.model_fields}
    )
    current = app.target()
    pins = {} if answers.get("_reset_pins") else app.target_preferences()
    old = app.profile
    compare = set(ProfileData.model_fields) - {
        "zone",
        "boundary_minute",
        "activity_summary",
        "age_as_of",
    }
    if (
        old
        and current
        and not answers.get("_reset_pins")
        and all(getattr(old, key) == getattr(profile, key) for key in compare)
    ):
        return profile, None, pins, None, True
    try:
        target, detail = app.target_plan(profile, pins=pins)
    except RuleError as error:
        return profile, None, pins, str(error), False
    note = "Темп скорректирован с учётом данных анкеты." if detail.get("clamped") else None
    if detail.get("protein_adjusted"):
        copy = "Цель по белку скорректирована с учётом допустимых границ КБЖУ."
        note = f"{note} {copy}" if note else copy
    return profile, target, pins, note, False
