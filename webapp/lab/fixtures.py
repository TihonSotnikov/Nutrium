"""Reproducible, internally consistent synthetic diary scenarios."""

import random
from datetime import timedelta

from nutrium.application import uid
from nutrium.domain import Food
from nutrium.mini_service import dispatch
from nutrium.storage import Entry, SavedMeal
from nutrium.telegram_identity import TelegramDiary

# Typical prepared-food portions in grams; approximate per-100-g macros.
# Energy follows the same macro convention for every synthetic item.
BREAKFAST = (
    ("Овсяная каша на молоке с бананом", 300, 4.5, 3.8, 19.0),
    ("Омлет с овощами и сыром", 240, 10.5, 10.0, 3.5),
    ("Творог 5% с ягодами и йогуртом", 280, 13.0, 4.5, 8.0),
    ("Тосты с авокадо и яйцом", 230, 8.0, 12.0, 22.0),
)
MAINS = (
    ("Гречка с куриной грудкой", 420, 12.5, 4.2, 16.0),
    ("Паста с индейкой в томатном соусе", 420, 11.0, 5.2, 21.0),
    ("Рис с лососем и овощами", 390, 10.0, 8.0, 18.0),
    ("Картофель с запечённой говядиной", 420, 10.5, 6.5, 16.0),
    ("Булгур с курицей и овощами", 420, 11.5, 4.8, 17.0),
    ("Чечевица с тушёной индейкой", 420, 12.5, 4.0, 15.0),
    ("Рис с фасолью и курицей", 420, 11.0, 4.8, 19.0),
    ("Домашние котлеты с картофельным пюре", 400, 10.0, 8.2, 17.0),
)
SIDES = (
    ("Салат из огурцов и томатов с маслом", 180, 1.0, 5.0, 3.8),
    ("Цельнозерновой хлеб", 65, 8.5, 3.5, 43.0),
    ("Запечённые овощи", 200, 2.0, 4.0, 7.0),
)
SNACKS = (
    ("Греческий йогурт с фруктами", 220, 7.5, 3.0, 12.0),
    ("Яблоко и миндаль", 190, 3.0, 7.0, 15.0),
    ("Кефир 2,5% и банан", 300, 3.0, 2.0, 10.0),
    ("Сэндвич с сыром и индейкой", 170, 12.0, 8.5, 25.0),
)


def food(spec, scale=1):
    name, grams, protein, fat, carbs = spec
    return Food(
        name=name,
        amount=round(grams * scale, 1),
        unit="g",
        basis_amount=100,
        basis_unit="g",
        basis={
            "kcal": round(4 * protein + 9 * fat + 4 * carbs, 1),
            "protein": protein,
            "fat": fat,
            "carbs": carbs,
        },
    ).snapshot()


def menu(rng, calories):
    specs = [
        rng.choice(BREAKFAST),
        rng.choice(SNACKS),
        rng.choice(MAINS),
        rng.choice(SIDES),
        rng.choice(SNACKS),
        rng.choice(MAINS),
    ]
    variations = [rng.uniform(0.88, 1.12) for _ in specs]
    energy = sum(
        s[1] * v * (4 * s[2] + 9 * s[3] + 4 * s[4]) / 100 for s, v in zip(specs, variations)
    )
    return [food(s, v * calories / energy) for s, v in zip(specs, variations)]


def seed(factory, settings, chat, scenario, zone, now):
    profile = {
        "birth": "1998-06-15",
        "sex": "male",
        "height": 180,
        "weight": 85,
        "goal": "lose",
        "goal_weight": 78,
        "goal_months": 6,
        "training": "none",
        "training_duration": "none",
        "everyday_routine": "seated_mobile",
        "zone": zone,
        "circumstance_answer": "no",
    }
    if scenario == "new":
        return
    if scenario == "onboarding":
        with factory.begin() as db:
            app = TelegramDiary.for_chat(db, settings, chat, now, create=True)
            dispatch(app, "questionnaire", {"profile": profile, "step": 2})
        return

    start = now - timedelta(days=120)
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, settings, chat, start, create=True)
        if scenario == "restricted":
            profile = {**profile, "circumstance_answer": "yes", "risk": "eating_disorder"}
        preview = dispatch(app, "profile_preview", {"profile": profile})
        dispatch(
            app,
            "profile_confirm",
            {
                "id": preview["id"],
                "version": preview["version"],
                "use_target": bool(preview["preview"]["target"]),
                "preferences": {"meal_enabled": True},
            },
        )
        enrollment = app.record("mini_test", "enrolled")
        if enrollment:
            enrollment.created = now - timedelta(days=8 if scenario == "survey" else 1)
        if scenario == "restricted":
            return
        reference = preview["preview"].get("initial_reference")
        target = app.target()
        if target is None or reference is None:
            raise RuntimeError("The synthetic weight-loss profile has no energy target")
        target_values = {"id": target.id, **app.target_values(target)}
        rng = random.Random(42017)
        app = TelegramDiary.for_chat(db, settings, chat, now)
        current = app.day_at(now)
        days = [current]
        for _ in range(120):
            days.append(app.adjacent(days[-1], -1))
        weight = 85.0
        noise = 0.0
        # A rough energy-balance heuristic ONLY for generating plausible fixtures.
        # It is not a forecast, medical recommendation, or Nutrium's algorithm.
        for i, day in enumerate(reversed(days)):
            today = day.id == current.id
            expenditure = reference - (85 - weight) * 18
            intake = max(
                1550, min(3200, expenditure - 350 + rng.gauss(0, 170) + (500 if i % 13 == 6 else 0))
            )
            items = menu(rng, intake)
            noise = 0.65 * noise + rng.gauss(0, 0.22)
            observed = round(weight + noise, 1)
            existing = app.entries(day)
            if (
                (today or i % 5 != 3)
                and i not in (15, 58, 92)
                and not any(row.kind == "weight" for row in existing)
            ):
                db.add(
                    Entry(
                        id=uid(),
                        owner=app.owner,
                        day=day.id,
                        config=day.config,
                        kind="weight",
                        confirmed=min(now, day.start + timedelta(hours=3)),
                        data={"value": observed},
                    )
                )
            missing = i in (12, 39, 67, 94)
            partial = i % 11 == 4
            if not missing and not (today and scenario in ("empty", "weight")):
                # Breakfast, snack, lunch, salad, snack, dinner in local diary time.
                count = 3 if today else 2 if partial else len(items)
                for j, item in enumerate(items[:count]):
                    timestamp = day.start + timedelta(hours=(4, 6, 9, 9, 12, 15)[j])
                    if today:
                        timestamp = min(timestamp, now - (count - j - 1) * timedelta(seconds=1))
                        timestamp = max(timestamp, day.start)
                    db.add(
                        Entry(
                            id=uid(),
                            owner=app.owner,
                            day=day.id,
                            config=day.config,
                            kind="food",
                            confirmed=timestamp,
                            data=item,
                        )
                    )
            if not today:
                day.closed = True
                day.historical_target = target_values
                day.status = None if missing else "incomplete" if partial else "complete"
                weight -= (expenditure - intake) / 7700
        for spec in (*BREAKFAST[:2], *MAINS[:3], *SNACKS[:2]):
            db.add(SavedMeal(id=uid(), owner=app.owner, data=food(spec)))
        if scenario == "weight":
            db.flush()
            for entry in app.entries(current):
                if entry.kind == "weight":
                    db.delete(entry)
        if scenario == "survey":
            enrollment = app.record("mini_test", "enrolled", {})
            enrollment.created = now - timedelta(days=8)
