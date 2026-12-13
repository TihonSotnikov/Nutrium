"""Synthetic history for isolated tests and validation only."""

from datetime import timedelta

from nutrium.application import uid
from nutrium.domain import Food, RuleError
from nutrium.storage import Entry, Record, SavedMeal, TargetVersion

FIXTURE = "round03-v1"
FOODS = (
    ("Овсяная каша с ягодами и орехами", 360, 132, 4.1, 5.2, 17.2),
    ("Гречка с куриной грудкой и овощами", 430, 147, 12, 4.1, 15.5),
    ("Творог с бананом и натуральным йогуртом", 300, 127, 9.5, 3.8, 13.7),
    ("Рис с лососем, авокадо и запечёнными овощами", 450, 180, 8.5, 8.1, 18),
    ("Бутерброд с цельнозерновым хлебом, сыром и индейкой", 210, 220, 12, 9, 23),
    ("Яблоко", 180, 52, 0.3, 0.2, 14),
)


def snapshot(index, scale=1):
    name, amount, kcal, protein, fat, carbs = FOODS[index % len(FOODS)]
    return Food(
        name=name,
        amount=round(amount * scale, 1),
        unit="g",
        basis_amount=100,
        basis_unit="g",
        basis={"kcal": kcal, "protein": protein, "fat": fat, "carbs": carbs},
    ).snapshot()


def load(app):
    app.require_diary()
    if not app.settings.synthetic or app.neutral_diary or app.mode == "tracker":
        raise RuleError("Тестовая история недоступна для этого аккаунта.")
    if marker := app.record("test_fixture", FIXTURE):
        return {**marker.data, "already_loaded": True}
    current = app.day_at(app.now)
    days = []
    cursor = current
    for _ in range(120):
        cursor = app.adjacent(cursor, -1)
        days.append(cursor)
    existing = app.entries_for_days(days)
    if any(existing.values()):
        raise RuleError("В дневнике уже есть история. Тестовые данные не добавлены.")
    targets = []
    for offset, values in (
        (99, (2300, 120, 80, 275)),
        (58, (2500, 130, 80, 315)),
        (20, (2180, 120, 80, 245)),
    ):
        day = days[offset - 1]
        target = TargetVersion(
            id=uid(),
            owner=app.owner,
            effective=day.start,
            kcal=values[0],
            protein=values[1],
            fat=values[2],
            carbs=values[3],
            details={"source": FIXTURE, "pins": {}},
        )
        app.db.add(target)
        app.db.flush()
        app.activate_target(target.id)
        app.db.flush()
        activation = app.db.scalar(
            app.records("target_activation").order_by(Record.key.desc()).limit(1)
        )
        activation.created = day.start
        targets.append((offset, target))
    food_count = weight_count = 0
    for offset, day in enumerate(days, 1):
        active = next((target for start, target in reversed(targets) if offset <= start), None)
        day.closed = True
        day.historical_target = {"id": active.id, **app.target_values(active)} if active else None
        day.status = "incomplete" if offset % 9 == 0 else "complete" if offset % 5 == 0 else None
        if offset in (2, 13, 37, 73, 110) or offset % 17 == 0:
            day.status = None
        else:
            for index in range(
                1 if offset in (1, 9) or day.status == "incomplete" else 3 + offset % 3
            ):
                food = snapshot(index + offset, 0.8 + (offset % 7) * 0.09)
                app.db.add(
                    Entry(
                        id=uid(),
                        owner=app.owner,
                        day=day.id,
                        config=day.config,
                        kind="food",
                        confirmed=day.start + timedelta(hours=4 + index * 2),
                        data=food,
                    )
                )
                food_count += 1
        if app.can_weigh and offset % 3 != 1 and offset != 2:
            app.db.add(
                Entry(
                    id=uid(),
                    owner=app.owner,
                    day=day.id,
                    config=day.config,
                    kind="weight",
                    confirmed=day.start + timedelta(hours=3),
                    data={"value": round(73 + offset * 0.022 + (offset % 7) * 0.07, 1)},
                )
            )
            weight_count += 1
    # Deliberate explicitly complete zero, distinct from missing.
    days[12].status = "complete"
    for index in range(len(FOODS)):
        app.db.add(SavedMeal(id=uid(), owner=app.owner, data=snapshot(index)))
    result = {"days": len(days), "food": food_count, "weight": weight_count, "meals": len(FOODS)}
    app.record("test_fixture", FIXTURE, result)
    return {**result, "already_loaded": False}
