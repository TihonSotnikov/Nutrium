"""Render synthetic Nutrium screens for Telegram payload tests."""

from datetime import UTC, datetime

from sqlalchemy import select

from nutrium.domain import METRICS, Food, Nutrition, ProfileData
from nutrium.recognition import Label, apply_label
from nutrium.screens import receipt_screen, render
from nutrium.storage import SavedMeal

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)
PROFILE = ProfileData(
    birth="1996-11-25", sex="female", weight=70, height=172, activity="low", strength=False
)
FOOD = Food(
    name="Сырники & йогурт",
    amount=160,
    unit="g",
    basis_amount=100,
    basis_unit="g",
    basis=Nutrition(kcal=172, protein=14, fat=8, carbs=11),
)


def progress_cases(app):
    targets = app.target_values(app.target())
    for name, values in (
        ("partial", dict(zip(METRICS, (1234, 9, 45, 123)))),
        ("near", {key: targets[key] - 0.1 for key in METRICS}),
        ("exact", targets),
        ("over", {key: targets[key] * 1.2 for key in METRICS}),
        ("large", dict(zip(METRICS, (12345, 9876, 80, 1234)))),
    ):
        transaction = app.db.begin_nested()
        try:
            food = FOOD.change(amount=100, basis=Nutrition(**values))
            app.record_food([food.snapshot()], day=app.day_at(app.now))
            screen = render(app, {"name": "today"})
        finally:
            transaction.rollback()
        yield f"today-{name}", screen


def cases(app):
    yield "pilot-intro", render(app, {"name": "pilot_intro"})
    yield "start", render(app, {"name": "start"})
    answers = {
        "age_years": 30,
        "age_as_of": NOW.date().isoformat(),
        "sex": "female",
        "height": 172,
        "weight": 70,
        "activity": "low",
        "strength": False,
        "goal": "maintain",
        "zone": "Europe/Moscow",
        "risk": None,
    }
    app.account.questionnaire = {}
    yield "onboard-age", render(app, {"name": "onboard"})
    for key, value in answers.items():
        app.account.questionnaire = {**app.account.questionnaire, key: value}
        if key not in {"age_years", "height"}:
            yield f"onboard-after-{key}", render(app, {"name": "onboard"})
    target, _ = app.target_plan(PROFILE)
    app.confirm_profile(PROFILE, target)
    for key in (
        "today",
        "diary",
        "measurements",
        "meals",
        "stats",
        "settings",
        "how",
        "schedule",
        "profile",
        "delete",
        "admin",
    ):
        yield key, render(app, {"name": key})
    yield from progress_cases(app)
    yield "reminder", render(app, {"name": "reminder", "kind": "weight"})
    for field in ("weight", "food", "pins", "clock", "day_start", "barcode", "schedule"):
        yield f"form-{field}", render(app, {"name": "form", "field": field})
    app.apply_meal({"name": FOOD.name, "items": [FOOD.snapshot()]})
    meal_id = app.db.scalar(select(SavedMeal.id))
    yield "saved-dish-detail", render(app, {"name": "meal", "id": meal_id})
    draft = app.new_food([FOOD])
    app.edit_draft(
        draft, uncertainty=["Вес оценён по фото, поэтому пищевая ценность указана приблизительно."]
    )
    yield "food-preview", render(app, {"name": "draft", "id": draft.id})
    processing = app.draft("food", processing=True)
    yield "food-processing", render(app, {"name": "draft", "id": processing.id})
    meal = app.draft("meal", items=[FOOD.snapshot()])
    yield "saved-dish-preview", render(app, {"name": "draft", "id": meal.id})
    label_draft = app.new_food([])
    app.edit_draft(
        label_draft,
        awaiting_label=True,
        question="Штрихкод распознан. Пришлите фото таблицы пищевой ценности.",
    )
    yield "catalog-fallback", render(app, {"name": "draft", "id": label_draft.id})
    app.edit_draft(label_draft, question=None)
    apply_label(
        app,
        label_draft,
        Label(
            name="Сывороточный протеин",
            energy=430,
            protein=80,
            fat=9,
            carbs=7,
            serving_mass=30,
        ).pending(),
    )
    yield "label-portion", render(app, {"name": "draft", "id": label_draft.id})
    app.cancel(label_draft)
    app.record(
        "notification",
        "f" * 32,
        {
            "state": {"name": "guide"},
            "buttons": [[("Как работает Nutrium", "how")]],
            "generation": app.account.generation,
        },
    )
    screen = render(app, {"name": "today"})
    screen.buttons.extend(app.notification_buttons())
    yield "active-notification-action", screen
    yield "feedback-ack", render(app, {"name": "feedback_ack", "text": "Отзыв отправлен."})

    target_draft = app.manual_target_draft({"kcal": 2200, "protein": 160, "fat": 80})
    yield "manual-target-preview", render(app, {"name": "draft", "id": target_draft.id})
    app.cancel(target_draft)
    yield (
        "manual-target-conflict",
        render(
            app,
            {
                "name": "pin_conflict",
                "pins": {"kcal": 900},
                "options": ["kcal"],
                "error": "Проверьте целевую калорийность.",
            },
        ),
    )
    result = app.confirm(draft.id, draft.version)
    yield "entry", render(app, {"name": "entry", "id": result["ids"][0]})
    yield "food-saved", receipt_screen(app, result)
    yield "kcal-chart", render(app, {"name": "chart", "metric": "kcal", "period": 7})
    yield "feedback", render(app, {"name": "feedback"})
    yield (
        "feedback-review",
        render(
            app,
            {"name": "feedback_review", "text": "Не грузится фото", "photos": ["synthetic-file"]},
        ),
    )
    app.confirm_profile(PROFILE.model_copy(update={"risk": "eating_disorder"}))
    yield "neutral-home", render(app, {"name": "today"})
    yield "neutral-history", render(app, {"name": "diary"})
