"""Historical calculation methods retained for comparison only."""

from math import ceil, floor, sqrt
from statistics import mean, median, quantiles

from scipy.stats import theilslopes

from nutrium.domain import METRICS, DailyFact, Goal, RuleError, Target, rounded


def calorie_goal(maintenance: float, goal: Goal, pace: float | None) -> tuple[int, bool]:
    if pace is None:
        offset = {
            "maintain": 0,
            "lose": -min(0.15 * maintenance, 500),
            "gain": min(0.10 * maintenance, 300),
        }[goal]
        return rounded(maintenance + offset), False
    if not (
        goal == "lose"
        and pace < 0
        or goal == "gain"
        and pace > 0
        or goal == "maintain"
        and pace == 0
    ):
        raise RuleError("Темп должен соответствовать выбранной цели.")
    raw = 7700 * pace / 7
    offset = max(-500, min(300, raw))
    return rounded(maintenance + offset), raw != offset


def solve_macros(
    calories: int,
    protein: float,
    age: int,
    pins: dict[str, int],
    *,
    minimum: int = 1,
    maximum: int = 10_000,
) -> Target:
    """Search calories by distance and use the exact integer macro constraints."""
    if set(pins) - set(METRICS) or any(v < 0 for v in pins.values()):
        raise RuleError("Введите целые неотрицательные значения.")
    if not minimum <= calories <= maximum and "kcal" not in pins:
        raise RuleError("Цель выходит за допустимый диапазон.")
    fat_low, protein_high = (25, 30) if age <= 18 else (20, 35)
    p_pin, f_pin, c_pin = (pins.get(key) for key in METRICS[1:])
    if "kcal" in pins:
        candidates = (pins["kcal"],)
    elif all(value is not None for value in (p_pin, f_pin, c_pin)):
        candidates = (4 * p_pin + 9 * f_pin + 4 * c_pin,)
    else:
        candidates = sorted(range(minimum, maximum + 1), key=lambda k: (abs(k - calories), k))
    for k in candidates:
        if not minimum <= k <= maximum:
            continue
        low_f, high_f = ceil(fat_low * k / 900), floor(35 * k / 900)
        fats = (f_pin,) if f_pin is not None else range(low_f + (k - low_f) % 4, high_f + 1, 4)
        best = None
        for f in fats:
            if not low_f <= f <= high_f or (k - 9 * f) % 4:
                continue
            subtotal = (k - 9 * f) // 4
            low_p = max(ceil(10 * k / 400), subtotal - floor(65 * k / 400))
            high_p = min(floor(protein_high * k / 400), subtotal - ceil(45 * k / 400))
            if c_pin is not None:
                low_p, high_p = max(low_p, subtotal - c_pin), min(high_p, subtotal - c_pin)
            if low_p > high_p:
                continue
            wanted = (p_pin,) if p_pin is not None else {floor(protein), ceil(protein)}
            proteins = [p for p in wanted if low_p <= p <= high_p]
            if not proteins and p_pin is None:
                proteins = [min(high_p, max(low_p, rounded(protein)))]
            for p in proteins:
                c = subtotal - p
                rank = (
                    abs(p - protein),
                    abs(9 * f - k * 0.25),
                    abs(4 * c - (k * 0.75 - 4 * protein)),
                    f,
                )
                if best is None or rank < best[0]:
                    best = rank, Target(kcal=k, protein=p, fat=f, carbs=c)
        if best:
            return best[1]
    raise RuleError("Для этих закреплений нет точного сочетания в допустимых пределах.")


def step_estimate(s: float, a: float, observation: float, n: int) -> tuple[float, float]:
    smoothed = s + 0.5 * n / 28 * (observation - s)
    delta = smoothed - a
    published = a if abs(delta) <= 100 else a + max(-200, min(200, delta))
    return smoothed, published


def evaluate_window(facts: list[DailyFact], s: float, a: float) -> dict:
    def eligible(day):
        if day.status is not None:
            return day.status == "complete"
        return day.has_food and day.target is not None and day.kcal >= day.target / 2

    food, weight = [d for d in facts if eligible(d)], [d for d in facts if d.weight is not None]
    span = longest = 0
    for day in facts:
        span = 0 if eligible(day) else span + 1
        longest = max(longest, span)
    first = sum(d.weight is not None for d in facts[:7])
    last = sum(d.weight is not None for d in facts[-7:])
    n = len(food)
    result = {
        "n": n,
        "weight_days": len(weight),
        "first": first,
        "last": last,
        "longest": longest,
        "q": n / 28,
        "input_s": s,
        "input_a": a,
    }
    if len(facts) != 28:
        return {**result, "reason": "Нужно 28 завершённых дней наблюдения."}
    if n < 23 or longest > 3:
        return {**result, "reason": "Нужно 23 полных дня питания, без пропусков дольше трёх дней."}
    if len(weight) < 14 or min(first, last) < 3:
        return {**result, "reason": "Нужно 14 измерений веса, по три в первой и последней неделях."}
    slope = float(theilslopes([d.weight for d in weight], [d.number for d in weight]).slope)
    calories = mean(d.kcal for d in food)
    observation = calories - 7700 * slope
    smoothed, published = step_estimate(s, a, observation, n)
    return {
        **result,
        "c": calories,
        "v": slope,
        "observation": observation,
        "s": smoothed,
        "estimate": published,
    }


def v2_eligible(day):
    if not day.has_food or day.kcal <= 0:
        return False
    if day.status is not None:
        return day.status == "complete"
    return day.target is None or day.kcal >= day.target / 2


def complete_intervals_v2(facts: list[DailyFact], *, prior: float, current: float) -> dict:
    """Estimate adult expenditure from matched weight/energy intervals in a recent window."""
    # Within a contiguous sequence, cumulative energy at each start excludes that day's food.
    segments, points = [], []
    energy = 0.0
    end = None
    for day in facts:
        if end is not None and abs(day.number - end) > 1e-6:
            segments.append(points)
            points, energy = [], 0.0
        if day.weight is not None:
            points.append((day.number, day.weight, energy))
        if v2_eligible(day):
            energy += day.kcal
        else:
            segments.append(points)
            points, energy = [], 0.0
        end = day.number + day.duration
    segments.append(points)
    result = {
        "n": sum(v2_eligible(day) for day in facts),
        "weight_days": sum(day.weight is not None for day in facts),
        "input_s": prior,
        "input_a": current,
    }
    recent = [day for day in facts[-14:] if v2_eligible(day) and day.duration >= 0.75]
    low = sum(day.target is not None and day.kcal / day.duration < day.target / 2 for day in recent)
    if low >= 3 and 3 * low >= len(recent):
        return {
            **result,
            "reason": "Записей о питании пока недостаточно, чтобы безопасно менять оценку.",
        }
    candidates = [
        (
            stop - start,
            (end_energy - begin_energy) / (stop - start),
            (end_weight - begin_weight) / (stop - start),
        )
        for segment in segments
        if len(segment) >= 4
        for i, (start, begin_weight, begin_energy) in enumerate(segment)
        for stop, end_weight, end_energy in segment[i + 1 :]
        if stop - start >= 4.5 and end - stop <= 7
    ]
    if not candidates or max(days for days, _, _ in candidates) < 5.5:
        return {
            **result,
            "reason": (
                "Нужно не меньше четырёх измерений веса примерно за неделю без пропусков в питании."
            ),
        }
    span = max(days for days, _, _ in candidates)
    pairs = [(c, slope) for days, c, slope in candidates if days >= span * 0.65]
    observations = [c - 7700 * slope for c, slope in pairs]
    observation = median(observations)
    if len(observations) >= 4:
        q1, _, q3 = quantiles(observations, method="inclusive")
        # Longer windows include more separate weeks but pairs themselves overlap.
        scatter = (q3 - q1) / (1.35 * sqrt(max(1, span / 7)))
    else:
        scatter = 0
    residuals = []
    for segment in segments:
        if len(segment) < 4 or segment[-1][0] - segment[0][0] < 5.5 or end - segment[-1][0] > 7:
            continue
        adjusted = [weight - (energy - observation * t) / 7700 for t, weight, energy in segment]
        center = median(adjusted)
        residuals.append(median(abs(value - center) for value in adjusted))
    noise_kg = max(0.45, 2.2 * max(residuals, default=0))
    uncertainty = max(80, noise_kg * 7700 / span, scatter)
    gain = 320**2 / (320**2 + uncertainty**2)
    suggested = prior + gain * (observation - prior)
    result.update(
        effective_days=round(span, 2),
        pairs=len(pairs),
        c=median(c for c, _ in pairs),
        v=median(slope for _, slope in pairs),
        observation=observation,
        uncertainty=uncertainty,
        s=suggested,
    )
    if span < 12 and (abs(observation - prior) < 1.25 * uncertainty or len(pairs) < 2):
        return {**result, "reason": "Пока слишком мало данных, чтобы уточнить энергозатраты."}
    # Keep a stable learned estimate when a noisy new value moves it only slightly.
    delta = suggested - current
    deadband = 150 if span < 12 else 120
    estimate = current if abs(delta) < deadband else current + max(-150, min(150, delta))
    return {**result, "estimate": estimate}
