from datetime import timedelta

from test_workflows import FOOD, NOW, OWNER, PILOT, enroll

from nutrium.analytics import history_series
from nutrium.telegram_identity import TelegramDiary


def test_chart_series_keeps_gaps_and_historical_targets(factory):
    enroll(factory)
    with factory.begin() as db:
        diary = TelegramDiary.open(db, PILOT, OWNER, NOW)
        day = diary.day_at(NOW)
        draft = diary.new_food([FOOD], day=day.id)
        diary.confirm(draft.id, draft.version)
        expected = diary.target_values(diary.target())
    with factory.begin() as db:
        diary = TelegramDiary.open(db, PILOT, OWNER, NOW + timedelta(days=1))
        yesterday, today = history_series(diary, period=2)
        assert yesterday.day == day.id
        assert yesterday.closed and not today.closed
        assert yesterday.actual["kcal"] == 52
        assert yesterday.target == expected
        assert today.actual["kcal"] is None
        assert today.completeness == "missing"
