"""Telegram view of immutable report facts."""

from nutrium.domain import RuleError, rounded
from nutrium.scheduling import report_insights
from nutrium.screens import OBSERVATION_HINT, TODAY, Screen, decimal, display_date, nutrition
from nutrium.storage import Record


def report_screen(app, key):
    app.require_personal()
    row = app.owned(Record, key)
    if row.kind != "report":
        raise RuleError("Отчёт недоступен.")
    data = row.data
    food = [
        f"Дней с записями · {data['logged']} из {data['period']}"
        if data["logged"]
        else "Записей о питании за этот период нет."
    ]
    food_metrics = [("Среднее за день", nutrition(data["average"]))] if data["logged"] else []
    if data["compared"]:
        food_metrics.append(
            (
                f"Отклонение от цели за {data['compared']} дн.",
                nutrition(data["difference"]),
            )
        )
    if omitted := data.get("incomplete", 0) + data.get("unknown", 0):
        food.append(f"Дней с неполной или неподтверждённой записью · {omitted}")
    if recurring := [name for name, count in data.get("frequent_foods", []) if count > 1]:
        food.append("Часто в записях · " + ", ".join(recurring))
    weights = data["weight"]
    image = None
    if weights:
        from nutrium.charts import render_weight_report

        weight = f"Измерений · {len(weights)}\nПоследнее · {decimal(weights[-1][1])} кг"
        if len(weights) >= 4:
            observed = weights[-1][1] - weights[0][1]
            weight += f"\nМежду первым и последним измерениями · {decimal(observed)} кг"
        image = render_weight_report(
            data.get("weight_chart") or [(*point, None) for point in weights],
            dark=bool(app.account.settings.get("dark_charts", True)),
        )
    else:
        weight = "Измерений веса за этот период нет."
    assessment = []
    if data["estimate"] is not None:
        assessment.append(
            f"Для сохранения веса по дневнику · около {rounded(data['estimate'])} ккал/день"
        )
    elif data["initial"] is not None:
        assessment.append(
            f"Для сохранения веса по анкете · около {rounded(data['initial'])} ккал/день"
        )
    if data["check_date"]:
        assessment.append(f"Последний расчёт · {display_date(app, data['check_date'])}")
    if data["reason"]:
        assessment.append(data["reason"])
    current = app.account.observation.get("last")
    check = app.db.get(Record, current) if current else None
    buttons = [[("Статистика", "stats"), TODAY]]
    styles = {}
    if check and "estimate" in check.data:
        buttons.insert(0, [("Пересчитать цель", "proposal")])
        styles["proposal"] = "primary"
    else:
        assessment.append("Новая цель пока не предлагается.")
    observations = []
    if data["estimate"] is None and app.personal_guidance:
        observations.append(OBSERVATION_HINT)
    if data["logged"] < data["period"]:
        observations.append("Средние значения рассчитаны по дням с записями.")
    if len(weights) < 3:
        observations.append("Добавьте измерения веса, чтобы видеть динамику.")
    if not observations:
        observations.extend(
            report_insights(
                {**data, "can_suggest": data.get("can_suggest") and app.personal_guidance}
            ).values()
        )
    if not observations:
        observations.append("За этот период можно посмотреть средние и отдельные измерения.")
    sections = [("Питание", "\n".join(food)), *food_metrics, ("Вес", weight)]
    if data["active_target"]:
        sections.append(("Цель на момент отчёта", nutrition(data["active_target"])))
    if assessment:
        sections.append(("Оценка и цель", "\n".join(assessment)))
    if observations:
        sections.append(("Наблюдения", "\n".join(observations[:2])))
    start = display_date(app, data["start"])
    end = display_date(app, data["end"])
    return Screen(
        buttons=buttons,
        image=image,
        title="Отчёт",
        subtitle=f"{start} — {end}",
        styles=styles,
        image_alt="Измерения веса за период отчёта, кг",
        sections=sections,
    )
