"""Headless chart rendering with Russian labels and explicit gaps."""

from functools import lru_cache
from io import BytesIO
from math import isnan, nan
from statistics import mean

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from nutrium.analytics import history_series
from nutrium.domain import METRICS, RuleError, rounded
from nutrium.screens import BACK, LABELS, Screen, decimal

METRIC_NAMES = {**LABELS, "weight": "Вес", "estimate": "Расход калорий", "height": "Рост"}


def figure(rows, layers, title, unit, *, dark=True, secondary=False):
    return draw_figure(
        tuple(rows),
        tuple((tuple(values), name, tuple(style.items())) for values, name, style in layers),
        title,
        unit,
        dark=dark,
        secondary=secondary,
    )


def warm_renderer():
    """Initialize the plotting backend and font cache before the first user chart."""
    figure(
        ["2026-01-01", "2026-01-02"],
        [([1, 2], "Измерения", {"marker": "o"})],
        "Вес",
        "кг",
    )
    draw_figure.cache_clear()


@lru_cache(maxsize=32)
def draw_figure(rows, layers, title, unit, *, dark, secondary):
    ink, grid, background = (
        ("#E2E8F0", "#35445C", "#111B2D") if dark else ("#172A45", "#E4EAF3", "#FBFCFF")
    )
    colors = (
        ("#8BB9FE", "#58D7B7", "#F2BC75", "#ECA0DD")
        if dark
        else ("#2458AE", "#137D6E", "#A1510C", "#8B3E83")
    )
    chart = Figure(figsize=(7.6, 4.5), layout="constrained", dpi=120, facecolor=background)
    FigureCanvasAgg(chart)
    ax = chart.subplots()
    xpos = list(range(len(rows)))
    ax.set_facecolor(background)
    second = ax.twinx() if secondary else None
    handles = []
    for i, (values, name, style) in enumerate(layers):
        style = dict(style)
        axis = second if style.pop("secondary", False) else ax
        index = style.pop("palette", i)
        if dark:
            style.pop("color", None)
        style.setdefault("color", colors[index % len(colors)])
        (line,) = axis.plot(xpos, values, label=name, linewidth=2.4, markersize=4.5, **style)
        handles.append(line)
    if second is not None:
        second.set_ylabel("г", color=ink)
        second.tick_params(colors=ink)
        second.spines[["top", "left", "bottom"]].set_visible(False)
        second.spines["right"].set_color(grid)
        second.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.set_title(title, loc="left", color=ink, fontsize=13, fontweight="bold", pad=12)
    ax.set_ylabel(unit, color=ink)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.tick_params(axis="both", colors=ink)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["bottom", "left"]].set_color(grid)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.xaxis.set_major_formatter(
        FuncFormatter(
            lambda value, pos: (
                f"{rows[int(value)][8:10]}.{rows[int(value)][5:7]}"
                if value.is_integer() and 0 <= value < len(rows)
                else ""
            )
        )
    )
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: decimal(value)))
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=grid)
    ax.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.10),
        frameon=False,
        labelcolor=ink,
        ncols=min(3, len(handles)),
        fontsize=9,
    )
    file = BytesIO()
    chart.savefig(file, format="png")
    return file.getvalue()


def render_weight_report(weights, *, dark=True):
    return figure(
        [point[0] for point in weights],
        [
            (
                [point[1] if point[1] is not None else nan for point in weights],
                "Измерения",
                {"marker": "o", "linestyle": "None"},
            ),
            (
                [point[2] if point[2] is not None else nan for point in weights],
                "Среднее за 7 дней",
                {"color": "#266C64"},
            ),
        ],
        "Вес",
        "кг",
        dark=dark,
    )


def chart_screen(app, state):
    metric, period = state["metric"], state["period"]
    if metric not in METRIC_NAMES:
        raise RuleError("Выберите показатель и период.")
    if metric == "estimate":
        app.require_personal()
    points = history_series(app, period=period, lookback=6 if metric == "weight" else 0)
    visible = points[-period:] if period else points
    metrics = tuple(key for key in METRICS if key in state.get("metrics", [metric]))
    if metric in METRICS and not metrics:
        metrics = (metric,)
    title = (
        METRIC_NAMES[metric]
        if len(metrics) < 2
        else "Калории, белки, жиры и углеводы"
        if "kcal" in metrics
        else "Белки, жиры и углеводы"
    )
    mixed_units = "kcal" in metrics and len(metrics) > 1
    labels = [point.date for point in visible]
    image = None
    layers = []
    unit = "г"
    if metric == "estimate":
        estimates = [point.estimate if point.estimate is not None else nan for point in visible]
        targets = [point.target["kcal"] if point.target else nan for point in visible]
        layers.extend(
            [
                (estimates, "Оценки расхода", {"marker": "o"}),
                (targets, "Дневная цель", {"linestyle": "--"}),
            ]
        )
        unit = "ккал/день"
    elif metric in ("weight", "height"):
        values = [
            point.actual[metric] if point.actual[metric] is not None else nan for point in points
        ]
        layers.append((values[-len(visible) :], "Измерения", {"marker": "o", "linestyle": "None"}))
        if metric == "weight":
            average = []
            for index in range(len(points) - len(visible), len(points)):
                samples = [
                    value for value in values[max(0, index - 6) : index + 1] if not isnan(value)
                ]
                average.append(mean(samples) if len(samples) >= 3 else nan)
            layers.append((average, "Среднее за 7 дней", {"color": "#266C64"}))
        unit = "кг" if metric == "weight" else "см"
    else:
        for key in metrics:
            actual = [p.actual[key] if p.actual[key] is not None else nan for p in visible]
            targets = [p.target[key] if p.target else nan for p in visible]
            style = {"palette": METRICS.index(key), "secondary": mixed_units and key != "kcal"}
            layers.append((actual, LABELS[key], {**style, "marker": "o"}))
            if len(metrics) == 1:
                layers.append((targets, "Дневная цель", {**style, "linestyle": "--", "palette": 1}))
        unit = "ккал" if "kcal" in metrics else "г"
    if labels and any(any(not isnan(value) for value in values) for values, _, _ in layers):
        image = figure(
            labels,
            layers,
            title,
            unit,
            dark=bool(app.account.settings.get("dark_charts", True)),
            secondary=mixed_units,
        )
    samples = [value for value in layers[0][0] if not isnan(value)]
    text = "Записей пока нет."
    if metric == "estimate":
        text = "Оценка того, сколько калорий в день нужно для сохранения веса."
        if samples:
            text += f"\n\nПоследняя оценка · {rounded(samples[-1])} ккал в день"
        else:
            text += "\n\nЗа этот период оценок по дневнику пока нет."
    elif len(metrics) > 1:
        if any(any(not isnan(value) for value in values) for values, _, _ in layers):
            text = (
                "Записанное питание. Калории слева, граммы справа."
                if mixed_units
                else "Записанное питание, в граммах."
            )
    elif samples:
        latest = decimal(samples[-1]) if metric in ("height", "weight") else rounded(samples[-1])
        text = (
            f"Последнее значение · {latest} {unit}\nЗаписи · {len(samples)} из {len(visible)} дней"
        )
        if len(samples) > 1 and metric in ("weight", "height"):
            delta = samples[-1] - samples[0]
            sign = "+" if delta > 0 else ""
            text += f"\nИзменение за период · {sign}{decimal(round(delta, 1))} {unit}"
    elif image:
        text = "Есть дневная цель, записи о питании за этот период пока отсутствуют."
    if len(metrics) == 1:
        usable = [point for point in visible if point.completeness in ("recorded", "complete")]
        if usable:
            average = mean(point.actual[metric] for point in usable)
            text += f"\nВ среднем за дни с записями · {rounded(average)} {unit}"
    period_labels = {7: "7 дней", 30: "30 дней", 90: "90 дней", 0: "Всё время"}
    ranges = [
        (f"✓ {label}" if count == period else label, f"range:{count}")
        for count, label in period_labels.items()
    ]
    buttons = [ranges[:2], ranges[2:]]
    if metric in LABELS:
        options = [
            (f"✓ {label}" if key in metrics else label, f"chart_toggle:{key}")
            for key, label in LABELS.items()
        ]
        buttons.extend([options[:2], options[2:]])
    if (
        app.mode == "standard"
        and app.profile.age(app.today) in range(14, 19)
        and metric in ("weight", "height")
    ):
        buttons.append([(METRIC_NAMES[key], f"chart:{key}") for key in ("weight", "height")])
    return Screen(
        text,
        [*buttons, [BACK]],
        image=image,
        title=f"{title} · {period_labels.get(period, f'За {period} дн.')}",
        image_alt=f"График «{title.lower()}» за выбранный период, {unit}",
    )
