"""Measure synthetic chart stages without accessing any deployed diary data."""

import json
from datetime import UTC, datetime, timedelta
from statistics import median
from time import perf_counter

from nutrium.application import uid
from nutrium.config import Settings
from nutrium.domain import Food, Nutrition, ProfileData
from nutrium.presentation import TelegramDiary
from nutrium.storage import Base, Entry, sessions


def main():
    settings = Settings(_env_file=None, synthetic=True, pilot=True, allowlist="1")
    factory = sessions("sqlite:///:memory:")
    Base.metadata.create_all(factory.kw["bind"])
    start = datetime(2025, 1, 1, 12, tzinfo=UTC)
    with factory.begin() as db:
        app = TelegramDiary.synthetic_account(db, settings, 1, start)
        profile = ProfileData(
            birth="1995-01-01", sex="male", weight=75, height=180, activity="low", strength=False
        )
        target, _ = app.target_plan(profile)
        app.confirm_profile(profile, target)
        app.account.paid_until = start + timedelta(days=1000)
        for i in range(365):
            instant = start + timedelta(days=i)
            day = app.day_at(instant)
            food = Food(
                name="Синтетический продукт",
                amount=100 + i % 30,
                unit="g",
                basis_amount=100,
                basis_unit="g",
                basis=Nutrition(kcal=250, protein=18, fat=10, carbs=22),
            )
            for kind, data in [("food", food.snapshot())] * 3 + (
                [("weight", {"value": 75 + (i % 7) / 10})] if i % 2 == 0 else []
            ):
                db.add(
                    Entry(
                        id=uid(),
                        owner=app.owner,
                        day=day.id,
                        config=day.config,
                        kind=kind,
                        confirmed=instant,
                        data=data,
                    )
                )
        app.now = start + timedelta(days=364)
        db.flush()

        before = perf_counter()
        from nutrium import charts

        import_ms = (perf_counter() - before) * 1000
        timings = {}
        history_series, figure = charts.history_series, charts.figure

        def timed(name, function):
            def measure(*args, **kwargs):
                before = perf_counter()
                try:
                    return function(*args, **kwargs)
                finally:
                    timings[name] = (perf_counter() - before) * 1000

            return measure

        charts.history_series = timed("read_ms", history_series)
        charts.figure = timed("png_ms", figure)
        rows = []
        for metric, period in (("weight", 30), ("kcal", 30), ("weight", 0), ("kcal", 0)):
            state = {"metric": metric, "period": period, "name": "chart"}
            samples = []
            for _ in range(4):
                timings.clear()
                before = perf_counter()
                screen = charts.chart_screen(app, state)
                samples.append({**timings, "total_ms": (perf_counter() - before) * 1000})
                assert screen.image and screen.image.startswith(b"\x89PNG")
            rows.append(
                {
                    "metric": metric,
                    "period": period,
                    "first": samples[0],
                    "repeat_median": {
                        key: median(s[key] for s in samples[1:]) for key in samples[0]
                    },
                    "png_bytes": len(screen.image),
                }
            )
        print(json.dumps({"import_ms": import_ms, "days": 365, "results": rows}, indent=2))


if __name__ == "__main__":
    main()
