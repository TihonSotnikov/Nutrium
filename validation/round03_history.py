"""Measure the populated Mini App history endpoint with an isolated database."""

import json
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import event

from nutrium.storage import Base, sessions
from nutrium.telegram_identity import TelegramDiary
from validation.round03_fixture import load

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_miniapp_stage2 import OWNER, SETTINGS, Client


def main():
    with tempfile.TemporaryDirectory() as directory:
        factory = sessions(f"sqlite:///{directory}/fixture.sqlite")
        engine = factory.kw["bind"]
        Base.metadata.create_all(engine)
        client = Client(factory)
        client.enroll()
        with factory.begin() as db:
            fixture = load(TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC)))
        counter = [0]

        @event.listens_for(engine, "before_cursor_execute")
        def count(*args):
            counter[0] += 1

        samples, queries = [], []
        for _ in range(20):
            counter[0] = 0
            start = time.perf_counter()
            points = client.send("history", {"period": 366})
            samples.append(round((time.perf_counter() - start) * 1000, 2))
            queries.append(counter[0])
        print(
            json.dumps(
                {
                    "fixture": fixture,
                    "points": len(points),
                    "cold_ms": samples[0],
                    "median_ms": statistics.median(samples[1:]),
                    "max_ms": max(samples),
                    "queries": sorted(set(queries)),
                    "samples_ms": samples,
                }
            )
        )


if __name__ == "__main__":
    main()
