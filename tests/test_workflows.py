from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from nutrium.config import Settings
from nutrium.domain import Food, Nutrition, ProfileData, RuleError, Target
from nutrium.ops import replay
from nutrium.scheduling import next_report, queue_due
from nutrium.storage import Account, Draft, Entry, Job, Record
from nutrium.telegram_identity import TelegramDiary as Diary

OWNER = 818
NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)
PROFILE = ProfileData(
    birth=date(1996, 11, 25), sex="male", height=180, weight=75, activity="inactive", strength=False
)
FOOD = Food(
    name="Яблоко",
    amount=100,
    unit="g",
    basis_amount=100,
    basis_unit="g",
    basis=Nutrition(kcal=52, protein=0.3, fat=0.2, carbs=13.8),
)
TARGET = Target(kcal=2550, protein=110, fat=70, carbs=370)
PILOT = Settings(pilot=True, allowlist=str(OWNER), polza_key="")


def enroll(factory, settings=PILOT, now=NOW, *, profile=PROFILE):
    with factory.begin() as db:
        app = Diary.synthetic_account(db, settings, OWNER, now)
        target, _ = app.target_plan(profile)
        app.confirm_profile(profile, target)


def test_confirm_after_boundary_edit_and_move(factory):
    enroll(factory)
    before = datetime(2026, 11, 26, 0, 59, tzinfo=UTC)
    after = before + timedelta(minutes=2)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, before)
        draft = app.new_food([FOOD, FOOD])
        key, version = draft.id, draft.version
        old_day = app.day_at(before).id
        assert draft.data["day"] == old_day
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, after)
        result = app.confirm(key, version)
        assert result == app.confirm(key, version)
        new = app.day_at(after)
        assert new.id != old_day and old_day == result["day"]
        first = app.owned(Entry, result["ids"][0])
        edit = app.draft(
            "edit",
            entry=first.id,
            base=first.version,
            day=old_day,
            items=[FOOD.change(amount=60).snapshot()],
        )
        app.confirm(edit.id, edit.version)
        assert first.day == old_day
        move = app.draft("move", entry=first.id, base=first.version, day=new.id)
        app.confirm(move.id, move.version)
        assert app.food_total(app.entries(new)).kcal == pytest.approx(31.2)
        assert app.food_total(app.entries(app.owned(type(new), old_day))).kcal == 52


def test_trial_restart_and_expiry(factory):
    commercial = Settings(pilot=False)
    enroll(factory, commercial)
    with factory.begin() as db:
        app = Diary.open(db, commercial, OWNER, NOW + timedelta(hours=1))
        expiration = app.account.trial_until
        assert expiration == NOW + timedelta(days=10)
        app.confirm_profile(PROFILE)
        app.clear()
        assert app.account.trial_until == expiration
    with factory.begin() as db:
        app = Diary.open(db, commercial, OWNER, NOW + timedelta(days=10))
        assert app.access() == "expired"
        with pytest.raises(RuleError):
            app.new_food([FOOD])


def test_manual_pins_survive_target_suspension(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        pins = {"kcal": 2200, "protein": 160, "fat": 80}
        draft = app.manual_target_draft(pins)
        app.confirm(draft.id, draft.version)
        assert app.target_values(app.target()) == {**pins, "carbs": 210}
        app.measure(app.day_at(NOW), "weight", 55)
        assert app.target() is None and app.target_preferences() == pins
        app.measure(app.day_at(NOW), "weight", 75)
        regenerated, _ = app.target_plan()
        assert regenerated.carbs == 210 and regenerated.fat == 80


def test_delayed_schedule_and_reminder(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.apply_settings(
            {"schedule": ["report", {"period": 7, "weekday": 6, "hour": 19, "minute": 0}]}
        )
        due = next_report(app)
        app.account.paid_until = due + timedelta(days=1)
        assert due == datetime(2026, 12, 6, 16, tzinfo=UTC)
        reminder = {"enabled": True, "hour": 19, "minute": 0}
        with pytest.raises(RuleError):
            app.apply_settings({"schedule": ["food", reminder]})
        app.apply_settings({"schedule": ["weight", reminder]})
        app.measure(app.day_at(NOW), "weight", 75)
        logged = app.new_food([FOOD])
        app.confirm(logged.id, logged.version)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW + timedelta(hours=4))
        queue_due(app)
        assert db.scalar(select(Job).where(Job.kind == "reminder")) is None
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, due)
        logged = app.new_food([FOOD], day=(due.date() - timedelta(days=1)).isoformat())
        app.confirm(logged.id, logged.version)
        queue_due(app)
        queue_due(app)
        assert len(db.scalars(select(Job).where(Job.kind == "report")).all()) == 1
        reminder = db.scalar(select(Job).where(Job.kind == "reminder"))
        assert reminder.data["kind"] == "weight"
        assert next_report(app, as_of=due + timedelta(seconds=1)) == due + timedelta(days=7)


def test_historical_target_and_zone_switch(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        today = app.day_at(NOW)
        new_target = app.set_target(TARGET, {"kcal": TARGET.kcal}, "manual")
        end = app.set_clock("America/Los_Angeles", 240)
        assert app.config_at(end - timedelta(seconds=1)).zone == "Europe/Moscow"
        assert app.config_at(end).zone == "America/Los_Angeles"
        today_key, target_key = today.id, new_target.id
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, end)
        current = app.day_at(end)
        assert current.id != today_key
        assert current.label == "2026-11-25"
        old = app.resolve_day("yesterday")
        assert old.id == today_key and old.label == current.label
        assert app.close_day(old).historical_target["id"] == target_key
        with pytest.raises(RuleError, match="несколько"):
            app.resolve_day(old.label)


def test_future_entries_survive_clock_changes_and_enter_history_on_their_day(factory):
    from nutrium.analytics import history_series

    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        current = app.day_at(NOW)
        app.measure(current, "weight", 75)
        earlier = app.adjacent(current, -1)
        app.set_intake_status(earlier.id, "complete")
        earlier_id = earlier.id
        confirmed = app.new_food([FOOD], day=current.id)
        current_entry = app.confirm(confirmed.id, confirmed.version)["ids"][0]
        historical_start = current.start
        target = app.set_target(TARGET, {"kcal": TARGET.kcal}, "manual")
        target_id = target.id
        saved = app.apply_meal({"items": [FOOD.snapshot()]})
        saved_data = dict(saved.data)
        saved_id = saved.id
        app.apply_settings(
            {"schedule": ["report", {"period": 7, "weekday": 6, "hour": 19, "minute": 0}]}
        )
        original_due = next_report(app)
        future = app.adjacent(current, 1)
        later = app.adjacent(future, 1)
        draft = app.new_food([FOOD], day=future.id)
        result = app.confirm(draft.id, draft.version)
        entry_id = result["ids"][0]
        app.measure(future, "weight", 77)
        later_draft = app.new_food([FOOD], day=later.id)
        assert app.latest_weight() == 75
        assert history_series(app)[-1].day == current.id
        assert all(point.day != future.id for point in history_series(app))
        app.apply_settings({"clock": ["America/Los_Angeles", 240]})
        shifted_due = next_report(app)
        assert shifted_due == original_due + timedelta(hours=11)
        app.apply_settings({"clock": ["Europe/Berlin", 360]})
        final_due = next_report(app)
        assert final_due == original_due + timedelta(hours=2)
        assert app.resolve_day(future.label).id == future.id
        assert app.resolve_day(later.label).id == later.id
        assert app.owned(Entry, entry_id).day == future.id
        app.confirm(later_draft.id, later_draft.version)
        start = future.start
        future_id = future.id
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, start)
        from nutrium.storage import SavedMeal

        assert app.day_at(start).id == future_id
        prior = app.owned(type(current), current.id)
        assert prior.start == historical_start
        assert app.owned(Entry, current_entry).day == prior.id
        assert app.close_day(prior).historical_target["id"] == target_id
        assert app.owned(type(current), earlier_id).status == "complete"
        app.set_intake_status(prior.id, "complete")
        assert prior.status == "complete"
        assert app.target().id == target_id
        assert app.owned(SavedMeal, saved_id).data == saved_data
        assert app.latest_weight() == 77
        point = history_series(app)[-1]
        assert point.day == future_id
        assert point.actual["kcal"] == 52
        assert point.actual["weight"] == 77
    # The new local recurrence is actually used, and a planned entry after
    # the report cutoff cannot enter the completed-period snapshot.
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, final_due - timedelta(days=1))
        logged = app.new_food([FOOD])
        app.confirm(logged.id, logged.version)
        future = app.new_food(
            [FOOD.change(name="Future meal")], day=app.day_at(final_due + timedelta(days=1)).id
        )
        app.confirm(future.id, future.version)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, final_due)
        queue_due(app)
        queue_due(app)
        (job,) = db.scalars(select(Job).where(Job.kind == "report")).all()
        assert datetime.fromisoformat(job.data["scheduled"]) == final_due
        assert job.data["clock"] == app.config_at(final_due).id
        report = db.get(Record, job.data["id"])
        assert report.data["frequent_foods"] == [[FOOD.name, 1]]


def test_low_intake_requires_completion_and_response_is_idempotent(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        preview = app.new_food([FOOD])
        day_id = app.confirm(preview.id, preview.version)["day"]
    at = datetime(2026, 11, 26, 7, tzinfo=UTC)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at)
        app.log_weight(76.2)
        queue_due(app)
        day = app.resolve_day(day_id)
        assert not app.fact(day).eligible
        assert db.scalar(select(Job).where(Job.kind == "completeness")) is None
        assert app.yesterday_completeness().id == day_id
        assert app.yesterday_completeness() is None
        replacement = app.log_weight(76.4)
        assert len([e for e in app.entries(app.day_at(app.now)) if e.kind == "weight"]) == 1
        assert app.latest_weight() == 76.2
        app.confirm(replacement.id, replacement.version)
        assert app.latest_weight() == 76.4
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at + timedelta(days=2))
        app.answer_prompt(day_id, "incomplete")
        app.answer_prompt(day_id, "complete")
        assert not app.fact(app.resolve_day(day_id)).eligible


def test_delete_replay_restored_snapshot(factory, tmp_path):
    enroll(factory)
    journal = tmp_path / "deletions.jsonl"
    config = PILOT.model_copy(update={"deletion_journal": str(journal)})
    with factory.begin() as db:
        app = Diary.open(db, config, OWNER, NOW + timedelta(hours=1))
        app.record("feedback", "note", {"text": "Пример"})
        restored_profile = app.account.profile
        app.delete_account()
    with factory.begin() as db:
        assert db.get(Account, OWNER) is None
        assert db.scalar(select(func.count()).select_from(Record)) == 0
        # Represent an account from a backup predating the deletion.
        account = Diary.open(db, config, OWNER, NOW, create=True)
        account.account.profile = restored_profile
    assert replay(factory, config, journal, NOW + timedelta(days=1)) == 1
    with factory() as db:
        assert db.get(Account, OWNER) is None


@pytest.mark.parametrize("secret", ["", "too-short"])
def test_real_recovery_requires_deletion_secret(factory, tmp_path, secret):
    from pydantic import SecretStr

    from nutrium.application import account_key
    from nutrium.ops import write_deletion

    enroll(factory)
    journal = tmp_path / "deletions.jsonl"
    original = "synthetic-recovery-fixture-secret-32-characters"
    cutoff = NOW + timedelta(hours=1)
    write_deletion(journal, account_key(OWNER, original), cutoff)
    config = Settings(
        _env_file=None,
        synthetic=False,
        deletion_secret=SecretStr(secret),
        deletion_journal=str(journal),
    )
    with pytest.raises(RuntimeError, match="deletion secret"):
        replay(factory, config, journal, cutoff)
    with factory() as db:
        assert db.get(Account, OWNER) is not None
    valid = config.model_copy(update={"deletion_secret": SecretStr(original)})
    assert replay(factory, valid, journal, cutoff) == 1


def test_recovery_rejects_unrecognized_journal_operation(factory, tmp_path):
    from nutrium.application import account_key
    from nutrium.ops import write_deletion

    enroll(factory)
    journal = tmp_path / "deletions.jsonl"
    write_deletion(journal, account_key(OWNER, "synthetic-ledger"), NOW, "unrecognized")
    with pytest.raises(RuntimeError, match="Invalid deletion journal"):
        replay(factory, PILOT, journal, NOW)
    with factory() as db:
        assert db.get(Account, OWNER) is not None


@pytest.mark.parametrize("age", [16, 30])
def test_observation_proposal_activation_and_correction(factory, age):
    from nutrium.analytics import energy_status

    profile = PROFILE.model_copy(update={"birth": NOW.date().replace(year=NOW.year - age)})
    enroll(factory, profile=profile)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        app.account.paid_until = NOW + timedelta(days=45)
    first = NOW + timedelta(days=1)
    food = FOOD.change(basis=Nutrition(kcal=3450, protein=115, fat=95, carbs=390))
    for offset in range(35):
        at = first + timedelta(days=offset)
        with factory.begin() as db:
            app = Diary.open(db, PILOT, OWNER, at)
            app.measure(app.day_at(at), "weight", 76)
            draft = app.new_food([food])
            row = app.confirm(draft.id, draft.version)
            if offset in (10, 19):
                mark = app.resolve_day(row["day"])
                mark.status = "complete"
        if offset == 25:
            with factory.begin() as db:
                assert Diary.open(db, PILOT, OWNER, at).daily_check() is None

    at = first + timedelta(days=28)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at)
        old = app.target()
        queue_due(app)
        check = app.published_observation()
        assert check.data["effective_days"] == 27
        assert check.data["estimate"] == pytest.approx(3450)
        assert app.daily_check() is None
        job = db.scalar(select(Job).where(Job.kind == "proposal"))
        draft = app.owned(Draft, job.data["draft"])
        assert app.proposal_valid(draft.data)
        assert draft.data["transition"]
        assert app.target().id == old.id
        app.confirm(draft.id, draft.version)
        active = app.target()
        assert active.kcal > old.kcal
        assert app.close_day(app.day_at(at - timedelta(days=1))).historical_target["id"] == old.id

        corrected = app.day_at(first + timedelta(days=13))
        entry = next(row for row in app.entries(corrected) if row.kind == "food")
        draft = app.draft("delete_entry", entry=entry.id, base=entry.version, day=corrected.id)
        app.confirm(draft.id, draft.version)
        assert app.learned_maintenance(app.profile) is None
        assert energy_status(app)["estimate"] is None
        assert check.data["invalidated"]
        assert app.target().id == active.id
        reevaluation = app.daily_check()
        assert reevaluation.id != check.id
        assert app.target().id == active.id
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, first + timedelta(days=35))
        assert app.daily_check().data["estimate"] == pytest.approx(3450)
        assert app.target().id == active.id


def test_corrected_observation_can_notify_again_for_the_same_calorie_target(factory):

    enroll(factory)
    first = NOW + timedelta(days=1)
    food = FOOD.change(basis=Nutrition(kcal=3450, protein=115, fat=95, carbs=390))
    for offset in range(36):
        with factory.begin() as db:
            app = Diary.open(db, PILOT, OWNER, first + timedelta(days=offset))
            app.account.paid_until = first + timedelta(days=60)
            day = app.day_at(app.now)
            app.measure(day, "weight", 76)
            app.record_food([food.snapshot()], day=day)
            if offset == 28:
                active = app.target().id
                queue_due(app)
                job = db.scalar(select(Job).where(Job.kind == "proposal"))
                old_id = job.data["draft"]
                old = app.owned(Draft, old_id)
                kcal = old.data["target"]["kcal"]
                assert app.proposal_valid(old.data)
            elif offset == 29:
                app.set_intake_status(app.day_at(first + timedelta(days=9)).id, "complete")
                old = app.owned(Draft, old_id)
                assert not app.proposal_valid(old.data)
                job = db.scalar(select(Job).where(Job.kind == "proposal"))
                queue_due(app)
                assert app.proposal().data["target"]["kcal"] == kcal
                assert len(db.scalars(select(Job).where(Job.kind == "proposal")).all()) == 1
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, first + timedelta(days=36))
        queue_due(app)
        queue_due(app)
        proposals = db.scalars(select(Job).where(Job.kind == "proposal")).all()
        assert len(proposals) == 2
        new = next(job for job in proposals if job.data["draft"] != old_id)
        draft = app.owned(Draft, new.data["draft"])
        assert draft.data["target"]["kcal"] == kcal
        assert app.proposal_valid(draft.data)
        assert app.target().id == active


def test_proposal_version_and_pin_removal_confirmation(factory):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        record = app.record("check", "sample", {"estimate": 2800, "window_end_at": NOW.isoformat()})
        app.account.observation = {
            **app.account.observation,
            "last": record.id,
            "estimate": 2800,
            "published": record.id,
        }
        old = app.target().id
        proposal = app.proposal()
        assert proposal and app.target().id == old
        manual = app.set_target(TARGET, {"kcal": TARGET.kcal}, "manual")
        with pytest.raises(RuleError, match="изменились"):
            app.confirm(proposal.id, proposal.version)
        assert app.proposal() is None
        proposal = app.proposal(change_calorie_pin=True)
        assert proposal.data["pins"]["kcal"] == proposal.data["target"]["kcal"]
        assert app.target().id == manual.id
        app.confirm(proposal.id, proposal.version)
        assert app.target().details["pins"]["kcal"] != TARGET.kcal


@pytest.mark.parametrize(
    "observed,margin,adjustment",
    [(3025, 50, 350), (2275, 50, -350), (2725, 50, None), (2800, 50, 150), (2800, 75, None)],
)
def test_adaptive_offer_keeps_active_target_until_approved(factory, observed, margin, adjustment):
    enroll(factory)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, NOW)
        check = app.record(
            "check",
            "qualified",
            {
                "estimate": observed,
                "estimate_low": observed - margin,
                "estimate_high": observed + margin,
                "window_end_at": NOW.isoformat(),
            },
        )
        app.account.observation = {
            **app.account.observation,
            "last": check.id,
            "published": check.id,
        }
        old = app.target()
        draft = app.proposal()
        assert app.target().id == old.id
        if adjustment is None:
            assert draft is None
            return
        assert draft.data["target"]["kcal"] == old.kcal + adjustment
        assert not draft.data["transition"]
        app.confirm(draft.id, draft.version)
        assert app.target().kcal == old.kcal + adjustment


def test_observed_expenditure_across_real_daylight_saving_boundary(factory):
    zone = "America/New_York"
    initial_time = datetime(2026, 2, 20, 16, tzinfo=UTC)
    profile = PROFILE.model_copy(update={"zone": zone})
    with factory.begin() as db:
        app = Diary.synthetic_account(db, PILOT, OWNER, initial_time)
        app.confirm_profile(profile, app.target_plan(profile)[0])
        app.account.paid_until = initial_time + timedelta(days=45)
        boundary_at = datetime.fromisoformat(app.account.observation["start"])
    elapsed = []
    for _ in range(28):
        at = boundary_at + timedelta(hours=10)
        with factory.begin() as db:
            app = Diary.open(db, PILOT, OWNER, at)
            day = app.day_at(at)
            boundary_at = app.end_of(day)
            duration = (boundary_at - day.start) / timedelta(days=1)
            elapsed.append(duration)
            app.measure(day, "weight", 75)
            food = FOOD.change(
                basis=Nutrition(kcal=2500 * duration, protein=100, fat=80, carbs=360)
            )
            draft = app.new_food([food])
            app.confirm(draft.id, draft.version)
    assert any(length == pytest.approx(23 / 24) for length in elapsed)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, boundary_at + timedelta(minutes=1))
        assert app.daily_check().data["estimate"] == pytest.approx(2500)


def test_miniapp_pending_completeness_survives_refresh_and_revising_answer(factory):
    from nutrium.mini_service import bootstrap

    enroll(factory)
    at = NOW + timedelta(days=1)
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at)
        previous = app.close_day(app.adjacent(app.day_at(at), -1))
        assert not bootstrap(app, offer_prompt=False).get("completeness")
        prompt = bootstrap(app)["completeness"]
        assert prompt["id"] == previous.id and prompt["status"] is None
        assert bootstrap(app, offer_prompt=False)["completeness"] == prompt
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at)
        assert bootstrap(app)["completeness"] == prompt
        app.set_intake_status(previous.id, "incomplete")
        assert not bootstrap(app).get("completeness")
        app.set_intake_status(previous.id, "complete")
        assert app.resolve_day(previous.id).status == "complete"
        app.set_intake_status(previous.id, None)
        assert bootstrap(app)["completeness"] == prompt
    with factory.begin() as db:
        app = Diary.open(db, PILOT, OWNER, at + timedelta(days=1))
        result = bootstrap(app, offer_prompt=False)
        assert result.get("completeness", {}).get("id") != previous.id
