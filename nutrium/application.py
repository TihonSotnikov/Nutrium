"""Account-scoped workflows shared by the bot, worker, and acceptance tests."""

import hashlib
import hmac
import json
import logging
import re
import secrets
from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta
from functools import cached_property
from statistics import median
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select

from nutrium.activity import VERSION as ACTIVITY_VERSION
from nutrium.config import Settings
from nutrium.domain import (
    ADULT_METHOD,
    EER_VERSION,
    FIRST_OBSERVATION_DAYS,
    METRICS,
    NEW_WEIGHTS,
    OBSERVATION_CADENCE,
    OBSERVATION_WINDOW,
    DailyFact,
    Food,
    Nutrition,
    ProfileData,
    RuleError,
    Target,
    boundary,
    diary_label,
    eer,
    estimate_expenditure,
)
from nutrium.policy import (
    AGE_COPY,
    PROPOSAL_DEADBAND,
    TARGET_POLICY_VERSION,
    TRACKER_COPY,
    expenditure_limits,
    parameters,
    plan_target,
    profile_mode,
    reached,
    validate_measurement,
    validate_profile,
    validate_target,
)
from nutrium.storage import (
    Account,
    Day,
    Deletion,
    Draft,
    Entry,
    Job,
    Record,
    SavedMeal,
    TargetVersion,
    TimeSetting,
    effective_limit,
)

DRAFT_TTL = timedelta(hours=24)


def uid() -> str:
    return uuid4().hex


def meal_name_key(name: str) -> tuple[str, ...]:
    return tuple(
        sorted(re.findall(r"\d+(?:[.,]\d+)?%?|[^\W\d_]+", name.casefold().replace("ё", "е")))
    )


def account_key(owner: int, secret: str) -> str:
    return hmac.new(secret.encode(), str(owner).encode(), hashlib.sha256).hexdigest()


def load_account(db, owner: int, *, lock=True) -> Account | None:
    if lock and db.bind.dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(owner)))
    return db.get(Account, owner)


class Diary:
    def __init__(self, db, settings: Settings, account: Account, now: datetime):
        self.db, self.settings, self.account, self.now = db, settings, account, now
        self.owner = account.id

    @classmethod
    def open(cls, db, settings, owner, now, *, create=False):
        account = load_account(db, owner)
        if account is None and create:
            account = Account(id=owner, generation=uid(), created=now)
            db.add(account)
            db.flush()
            db.add(
                TimeSetting(
                    id=uid(),
                    owner=owner,
                    effective=datetime(1970, 1, 1, tzinfo=UTC),
                    zone="Europe/Moscow",
                    minute=240,
                )
            )
            db.flush()
        return cls(db, settings, account, now) if account else None

    @classmethod
    def create(cls, db, settings, now):
        """Allocate an internal ID. Adapters authenticate and link external users separately."""
        return cls.open(db, settings, -1 - secrets.randbits(62), now, create=True)

    def access(self) -> str:
        if self.account.paid_until and self.account.paid_until > self.now:
            return "paid"
        if self.account.trial_until is None:
            return "onboarding"
        return "trial" if self.account.trial_until > self.now else "expired"

    def require_diary(self):
        if self.access() not in ("paid", "trial") or not self.account.profile:
            raise RuleError("Дневник недоступен. Откройте раздел «Доступ».")
        if self.profile_review_required:
            raise RuleError(TRACKER_COPY)

    @property
    def profile(self) -> ProfileData | None:
        return ProfileData.model_validate(self.account.profile) if self.account.profile else None

    @property
    def today(self) -> date:
        return self.now.astimezone(ZoneInfo(self.config_at(self.now).zone)).date()

    @property
    def diary_today(self) -> date:
        config = self.config_at(self.now)
        return diary_label(self.now, config.minute, config.zone)

    @property
    def mode(self) -> str:
        profile = self.profile
        if profile and self.account.settings.get("mini_age_band") == "under14":
            return "tracker"
        mode = profile_mode(profile, self.today, synthetic=self.settings.synthetic)
        if mode != "tracker":
            try:
                complete = (
                    profile.sex
                    and profile.height
                    and profile.classified_activity(self.today)
                    and (profile.weight or self.latest_weight())
                )
            except (ValueError, TypeError):
                complete = False
            if not complete:
                return "tracker"
        return mode

    @property
    def profile_review_required(self) -> bool:
        # Legacy restrictions and incomplete profiles require an explicit review.
        # They are not a second diary experience.
        return self.profile is not None and self.mode == "tracker"

    @property
    def can_weigh(self) -> bool:
        return not self.profile_review_required and self.weight_recording

    @property
    def weight_recording(self) -> bool:
        return self.account.settings.get("weight_recording", True)

    @property
    def personal_guidance(self) -> bool:
        return self.mode == "standard" and self.weight_recording and self.target() is not None

    def require_personal(self):
        self.require_diary()
        if self.mode == "tracker":
            raise RuleError(TRACKER_COPY)

    def owned(self, model, key):
        obj = self.db.get(model, key)
        if obj is None or obj.owner != self.owner:
            raise RuleError("Запись недоступна.")
        return obj

    def records(self, kind):
        return select(Record).where(Record.owner == self.owner, Record.kind == kind)

    def record(self, kind, key, data=None):
        existing = self.db.scalar(self.records(kind).where(Record.key == key))
        if existing is not None or data is None:
            return existing
        row = Record(owner=self.owner, id=uid(), kind=kind, key=key, created=self.now, data=data)
        self.db.add(row)
        return row

    def job(self, kind, key, data, due=None):
        row = Job(
            owner=self.owner,
            id=uid(),
            generation=self.account.generation,
            kind=kind,
            key=key,
            due=due or self.now,
            created=self.now,
            data=data,
        )
        self.db.add(row)
        return row

    @cached_property
    def _clocks(self) -> tuple[TimeSetting, ...]:
        # A Diary lives within one account lock. Reuse its clock history for
        # day boundaries, profile checks and scheduling within this operation.
        return tuple(
            self.db.scalars(
                select(TimeSetting)
                .where(TimeSetting.owner == self.owner)
                .order_by(TimeSetting.effective)
            )
        )

    def _next_clock_index(self, instant):
        return bisect_right(self._clocks, instant, key=lambda clock: clock.effective)

    def config_at(self, instant):
        index = self._next_clock_index(instant)
        return self._clocks[index - 1] if index else None

    def day_at(self, instant):
        config = self.config_at(instant)
        label = diary_label(instant, config.minute, config.zone)
        start = max(config.effective, boundary(label, config.minute, config.zone))
        row = self.db.scalar(select(Day).where(Day.owner == self.owner, Day.start == start))
        if row is None:
            row = Day(
                id=uid(), owner=self.owner, label=label.isoformat(), start=start, config=config.id
            )
            self.db.add(row)
            self.db.flush()
        return row

    def end_of(self, day):
        config = self.owned(TimeSetting, day.config)
        label = date.fromisoformat(day.label) + timedelta(days=1)
        following = boundary(label, config.minute, config.zone)
        while following <= day.start:
            label += timedelta(days=1)
            following = boundary(label, config.minute, config.zone)
        index = self._next_clock_index(day.start)
        if index < len(self._clocks):
            return min(following, self._clocks[index].effective)
        return following

    def resolve_day(self, value=None, *, clarify=False):
        current = self.day_at(self.now)
        if not value:
            return current
        if len(value) == 32:
            return self.owned(Day, value)
        if value == "yesterday":
            previous = self.day_at(current.start - timedelta(microseconds=1))
            expected = (date.fromisoformat(current.label) - timedelta(days=1)).isoformat()
            if clarify and previous.label != expected:
                try:
                    other = self.resolve_day(expected)
                except AmbiguousDay as error:
                    raise AmbiguousDay([previous, *error.matches]) from error
                except RuleError:
                    return previous
                if other.id != previous.id:
                    raise AmbiguousDay([previous, other])
            return previous
        try:
            label = date.fromisoformat(value)
        except ValueError as error:
            raise RuleError("Укажите дату в формате ГГГГ-ММ-ДД.") from error
        configs = self._clocks
        matches = []
        for i, config in enumerate(configs):
            start = boundary(label, config.minute, config.zone)
            if diary_label(config.effective, config.minute, config.zone) == label:
                start = max(start, config.effective)
            following = configs[i + 1].effective if i + 1 < len(configs) else None
            if config.effective <= start and (following is None or start < following):
                match = self.day_at(start)
                if match.label == value:
                    matches.append(match)
        if len(matches) > 1:
            raise AmbiguousDay(matches)
        if not matches:
            raise RuleError("Для этой даты нет дня дневника.")
        return matches[0]

    def adjacent(self, day, direction):
        instant = self.end_of(day) if direction > 0 else day.start - timedelta(microseconds=1)
        return self.day_at(instant) if datetime(1970, 1, 2, tzinfo=UTC) <= instant else day

    def set_clock(self, zone, minute, *, initial=False):
        ZoneInfo(zone)
        if initial:
            current = self.config_at(self.now)
            current.zone, current.minute = zone, minute
            return self.now
        day = self.day_at(self.now)
        effective = self.end_of(day)
        pending = self.config_at(effective)
        if pending.effective != effective:
            current = self.config_at(self.now)
            if (zone, minute) == (current.zone, current.minute):
                return effective
            pending = TimeSetting(
                id=uid(), owner=self.owner, effective=effective, zone=zone, minute=minute
            )
            self.db.add(pending)
            self.db.flush()
            del self._clocks
        elif (pending.zone, pending.minute) == (zone, minute):
            return effective
        # Future diary days may already contain entries. Keep their calendar dates
        # and IDs when the next clock configuration changes.
        self.rebase_future_days(pending, zone, minute)
        pending.zone, pending.minute = zone, minute
        return effective

    def rebase_future_days(self, config, zone, minute):
        days = self.db.scalars(
            select(Day)
            .where(Day.owner == self.owner, Day.start >= config.effective)
            .order_by(Day.start)
        ).all()
        if not days:
            return
        groups = self.entries_for_days(days)
        drafts = self.open_drafts()
        first_label = diary_label(config.effective, minute, zone)
        moves = []
        for day in days:
            label = date.fromisoformat(day.label)
            start = boundary(label, minute, zone)
            if label == first_label:
                start = max(start, config.effective)
            if start < config.effective:
                if groups[day.id] or any(day.id in json.dumps(d.data) for d in drafts):
                    raise RuleError(
                        "Новые настройки пропускают дату с записями или черновиками. "
                        "Перенесите их на другой день перед изменением времени."
                    )
                self.db.delete(day)
            else:
                moves.append((day, start))
        self.db.flush()
        # Earlier moves run from earliest to latest; later moves run in reverse.
        # This avoids transient collisions on the unique owner/start constraint.
        earlier = [(day, start) for day, start in moves if start <= day.start]
        later = [(day, start) for day, start in moves if start > day.start]
        for day, start in earlier + list(reversed(later)):
            day.start, day.config = start, config.id
            for entry in groups[day.id]:
                entry.config = config.id
            self.db.flush()

    def target(self):
        key = self.account.active_target
        if not key or self.mode == "tracker" or self.age_review_pending:
            return None
        row = self.owned(TargetVersion, key)
        try:
            self.validate_target(
                self.effective_profile(),
                Target(**self.target_values(row)),
                row.details.get("pins", {}),
                row.details.get("maintenance"),
                allow_reached=True,
                existing=True,
            )
        except (RuleError, ValueError):
            return None
        return row

    @staticmethod
    def target_values(row):
        return {key: getattr(row, key) for key in METRICS} if row else None

    def target_preferences(self):
        if "nutrition_pins" in self.account.settings:
            return dict(self.account.settings["nutrition_pins"])
        row = (
            self.db.get(TargetVersion, self.account.active_target)
            if self.account.active_target
            else None
        )
        if row is None or row.owner != self.owner:
            row = self.db.scalar(
                select(TargetVersion)
                .where(TargetVersion.owner == self.owner)
                .order_by(TargetVersion.effective.desc(), TargetVersion.id.desc())
                .limit(1)
            )
        return dict(row.details.get("pins", {})) if row else {}

    def set_target(self, target, pins, source, *, maintenance=None):
        if maintenance is None:
            maintenance = self.learned_maintenance(self.profile)
        self.validate_target(
            self.effective_profile(), target, pins, maintenance, allow_reached=True
        )
        row = TargetVersion(
            id=uid(),
            owner=self.owner,
            effective=self.now,
            details={
                "pins": pins,
                "source": source,
                "policy": TARGET_POLICY_VERSION,
                "maintenance": maintenance,
            },
            **target.model_dump(),
        )
        self.db.add(row)
        self.account.active_target = row.id
        self.account.settings = {**self.account.settings, "nutrition_pins": dict(pins)}
        self.activate_target(row.id)
        return row

    def activate_target(self, target_id):
        last = self.db.scalar(
            select(func.max(Record.key)).where(
                Record.owner == self.owner, Record.kind == "target_activation"
            )
        )
        self.record("target_activation", f"{int(last or 0) + 1:016d}", {"target": target_id})

    def close_day(self, day):
        end = self.end_of(day)
        if not day.closed and end <= self.now:
            activation = self.db.scalar(
                self.records("target_activation")
                .where(Record.created < end)
                .order_by(Record.created.desc(), Record.key.desc())
                .limit(1)
            )
            key = activation.data.get("target") if activation else None
            row = self.db.get(TargetVersion, key) if key else None
            day.historical_target = {"id": key, **self.target_values(row)} if row else None
            day.closed = True
        return day

    def restart_observation(self):
        profile = self.effective_profile()
        initial = eer(profile, self.today) if profile else None
        self.account.observation = {
            "id": uid(),
            "start": self.end_of(self.day_at(self.now)).isoformat(),
            "initial": initial[0] if initial else None,
            "row": initial[1] if initial else None,
            "version": EER_VERSION,
            "method": ADULT_METHOD,
            "estimate": None,
            "last": None,
            "age_group": self.age_group(profile),
        }

    def age_group(self, profile):
        if not profile:
            return None
        age = profile.age(self.today)
        return (
            profile_mode(profile, self.today, synthetic=self.settings.synthetic),
            age is not None and age < 19,
        )

    @property
    def age_band(self):
        age = self.profile.age(self.today) if self.profile else None
        return (
            "unknown"
            if age is None
            else "under14"
            if age < 14
            else "growth"
            if age < 19
            else "adult"
        )

    @property
    def age_review_pending(self):
        # A reviewed Mini App profile must explicitly cross a DRI branch boundary.
        reviewed = self.account.settings.get("mini_age_band")
        return reviewed is not None and reviewed != self.age_band

    def same_estimation_inputs(self, first, second):
        return bool(
            first
            and second
            and self.age_group(first) == self.age_group(second)
            and all(
                getattr(first, key) == getattr(second, key)
                for key in (
                    "birth",
                    "age_years",
                    "sex",
                    "height",
                    "activity",
                    "everyday_routine",
                    "training",
                    "training_duration",
                    "daily_movement",
                    "daily_steps",
                    "walking_minutes_week",
                    "walking_intensity",
                    "training_kind",
                    "training_sessions",
                    "training_minutes",
                    "training_intensity",
                    "strength_sessions",
                    "strength",
                    "endurance",
                )
            )
        )

    def published_observation(self):
        if not self.weight_recording or self.age_review_pending:
            return None
        period = self.account.observation
        if period.get("method") != ADULT_METHOD or not (key := period.get("published")):
            return None
        check = self.db.get(Record, key)
        if (
            check
            and not check.data.get("invalidated")
            and (
                self.now - datetime.fromisoformat(check.data["window_end_at"])
                <= timedelta(days=3 * OBSERVATION_CADENCE)
            )
        ):
            return check
        return None

    def learned_maintenance(self, profile):
        if (
            self.same_estimation_inputs(self.profile, profile)
            and tuple(self.account.observation.get("age_group", ())) == self.age_group(profile)
            and (check := self.published_observation())
        ):
            return check.data["estimate"]
        return None

    def latest_weight(self):
        row = self.db.scalar(
            select(Entry)
            .join(Day, Entry.day == Day.id)
            .where(Entry.owner == self.owner, Entry.kind == "weight", Day.start <= self.now)
            .order_by(Day.start.desc())
            .limit(1)
        )
        return row.data["value"] if row else None

    def recent_weight_trend(self):
        weights = self.db.execute(
            select(Day.start, Entry.data)
            .join(Entry, Entry.day == Day.id)
            .where(
                Entry.owner == self.owner,
                Entry.kind == "weight",
                self.now - timedelta(days=8) <= Day.start,
                Day.start <= self.now,
            )
            .order_by(Day.start)
        ).all()
        if (
            len(weights) >= 3
            and weights[-1][0] - weights[0][0] >= timedelta(days=4)
            and self.now - weights[-1][0] <= timedelta(days=3)
        ):
            return median(data["value"] for _, data in weights)
        return None

    def goal_reached(self):
        if not self.weight_recording or self.mode == "tracker" or not self.profile.goal_weight:
            return False
        trend = self.recent_weight_trend()
        return trend is not None and reached(self.profile.model_copy(update={"weight": trend}))

    def effective_profile(self, profile=None, weight=None):
        previous = self.profile
        profile = profile or previous
        if profile is None:
            return None
        if weight is None and previous and profile.weight == previous.weight:
            weight = self.recent_weight_trend() or self.latest_weight()
        return profile.model_copy(update={"weight": weight}) if weight is not None else profile

    def target_plan(
        self, profile=None, *, maintenance=None, pins=None, weight=None, step_from=None
    ):
        profile = self.effective_profile(profile, weight)
        if profile is None:
            raise RuleError(TRACKER_COPY)
        base = maintenance if maintenance is not None else self.learned_maintenance(profile)
        previous = self.profile
        return plan_target(
            profile,
            self.today,
            maintenance=base,
            pins=self.target_preferences() if pins is None else pins,
            step_from=step_from,
            synthetic=self.settings.synthetic,
            allow_reached=bool(
                previous
                and (previous.goal, previous.goal_weight) == (profile.goal, profile.goal_weight)
            ),
        )

    def validate_target(
        self, profile, target, pins, maintenance, *, allow_reached=False, existing=False, today=None
    ):
        if profile is None:
            raise RuleError(TRACKER_COPY)
        validate_target(
            profile,
            today or self.today,
            target,
            pins,
            synthetic=self.settings.synthetic,
            maintenance=maintenance,
            allow_reached=allow_reached,
            existing=existing,
        )

    def confirm_profile(
        self,
        profile,
        target=None,
        pins=None,
        *,
        record_initial_weight=False,
        record_changed_weight=True,
        initial_weight_version=0,
        preserve_target=False,
    ):
        if self.access() not in ("paid", "trial", "onboarding"):
            raise RuleError("Доступ истёк.")
        previous = self.profile
        review_required = self.profile_review_required
        try:
            today = self.today if previous else self.now.astimezone(ZoneInfo(profile.zone)).date()
        except (ValueError, KeyError) as error:
            raise RuleError("Укажите город или часовой пояс.") from error
        validate_profile(profile, today)
        if profile.age(today) is None or profile.age(today) < 14:
            raise RuleError(AGE_COPY)
        if profile.mode(today) != "standard" or not all(
            (profile.sex, profile.height, profile.weight, profile.classified_activity(today))
        ):
            raise RuleError(TRACKER_COPY)
        if profile.everyday_routine and (activity := profile.classified_activity(today)):
            profile = profile.model_copy(
                update={
                    "activity": activity,
                    "activity_source": "inferred",
                    "activity_version": ACTIVITY_VERSION,
                }
            )
        if review_required:
            self.deactivate_personal()
        effective = self.effective_profile(profile)
        same_estimation_inputs = self.same_estimation_inputs(previous, profile)
        learned = self.learned_maintenance(profile)
        pins = self.target_preferences() if pins is None else pins
        if target is not None:
            same_goal = previous and (previous.goal, previous.goal_weight) == (
                profile.goal,
                profile.goal_weight,
            )
            self.validate_target(
                effective, target, pins, learned, allow_reached=bool(same_goal), today=today
            )
        reset_target = target is None and (
            not same_estimation_inputs
            or (profile.goal, profile.goal_weight, profile.pace, profile.weight)
            != (previous.goal, previous.goal_weight, previous.pace, previous.weight)
        )
        changed_weight = (
            previous
            and profile.weight
            and previous.weight != profile.weight
            and profile.mode(today) != "tracker"
        )
        if changed_weight:
            validate_measurement("weight", profile.weight)
        if not previous or (profile.zone, profile.boundary_minute) != (
            previous.zone,
            previous.boundary_minute,
        ):
            self.set_clock(profile.zone, profile.boundary_minute, initial=previous is None)
        self.account.profile = profile.model_dump(
            mode="json", exclude={"risk", "circumstance_answer", "personalization"}
        )
        if self.account.settings.get("mini_age_band") == "under14":
            self.account.settings = {**self.account.settings, "mini_age_band": self.age_band}
        self.account.profile_version += 1
        self.account.questionnaire = None
        if self.access() == "onboarding":
            self.account.trial_until = self.now + timedelta(days=10)
        if changed_weight and record_changed_weight and self.can_weigh:
            self.measure(self.day_at(self.now), "weight", profile.weight, check_target=False)
        elif record_initial_weight and previous is None and profile.weight and self.can_weigh:
            self.measure(
                self.day_at(self.now),
                "weight",
                profile.weight,
                expected=initial_weight_version,
                check_target=False,
            )
        if self.mode == "tracker":
            self.deactivate_personal()
        else:
            if (
                not same_estimation_inputs
                or self.age_review_pending
                or not self.account.observation.get("initial")
            ):
                self.restart_observation()
            if target is not None:
                self.set_target(target, pins, "calculated", maintenance=learned)
                if (
                    not review_required
                    and self.weight_recording
                    and "report" not in self.account.settings
                ):
                    self.apply_settings(
                        {
                            "schedule": (
                                "report",
                                {"period": 7, "weekday": 6, "hour": 20, "minute": 0},
                            )
                        }
                    )
            elif self.age_review_pending or (reset_target and not preserve_target):
                self.clear_active_target()
            elif preserve_target and self.account.active_target and self.target() is None:
                # An accepted target cannot override current eligibility and safety policy.
                self.clear_active_target()
        if (
            profile.height
            and not self.profile_review_required
            and profile.age(today) in range(14, 19)
            and (not previous or previous.height != profile.height)
        ):
            day = self.day_at(self.now)
            self.measure(day, "height", profile.height)

    def clear_active_target(self):
        if self.account.active_target:
            if "nutrition_pins" not in self.account.settings:
                self.account.settings = {
                    **self.account.settings,
                    "nutrition_pins": self.target_preferences(),
                }
            self.account.active_target = None
            self.activate_target(None)

    def deactivate_personal(self):
        restricted = self.profile_review_required
        if restricted and self.age_band == "under14":
            # Keep even an older, unmarked child profile blocked across its
            # fourteenth birthday until a new eligible review is confirmed.
            self.account.settings = {**self.account.settings, "mini_age_band": "under14"}
        self.clear_active_target()
        if self.account.observation:
            self.account.observation = {}
        for job in self.db.scalars(
            select(Job).where(
                Job.owner == self.owner, Job.status.in_(("ready", "running", "sending"))
            )
        ):
            if job.kind == "mini_survey_notice":
                continue
            if restricted and job.kind == "mini_food":
                from nutrium.mini_recognition import fail

                row = self.db.get(Draft, job.data.get("draft"))
                if not (
                    row
                    and row.owner == self.owner
                    and row.state == "open"
                    and row.version == job.data.get("version")
                    and row.data.get("processing")
                ):
                    row = None
                fail(self, job, row, "Проверьте профиль и повторите распознавание.")
                continue
            if restricted and job.kind == "mini_voice":
                job.status, job.data = "failed", {"error": "Проверьте профиль и повторите запись."}
                continue
            if (
                job.kind in ("proposal", "completeness")
                or job.data.get("personal")
                or (restricted and job.kind in ("report", "reminder", "screen"))
            ):
                self.finish_reservation(job.data.get("reservation"), "released")
                job.status, job.data = "canceled", {}
        for draft in self.open_drafts():
            if draft.kind == "target" or (restricted and self.measurement_draft(draft)):
                self.cancel(draft)

    def measurement_draft(self, draft):
        if draft.kind == "measure":
            return True
        if draft.kind in ("edit", "move", "delete_entry") and draft.data.get("entry"):
            row = self.db.get(Entry, draft.data["entry"])
            return bool(row and row.owner == self.owner and row.kind != "food")
        return False

    def entries_for_days(self, days):
        items = {day.id: [] for day in days}
        for row in self.db.scalars(
            select(Entry)
            .where(Entry.owner == self.owner, Entry.day.in_(items))
            .order_by(Entry.confirmed, Entry.id)
        ):
            items[row.day].append(row)
        return items

    def entries(self, day):
        return self.db.scalars(
            select(Entry)
            .where(Entry.owner == self.owner, Entry.day == day.id)
            .order_by(Entry.confirmed, Entry.id)
        ).all()

    def food_total(self, entries):
        return Nutrition.total(
            [Food.from_snapshot(entry.data).actual() for entry in entries if entry.kind == "food"]
        )

    def fact(self, day, number=0):
        self.close_day(day)
        return self.build_fact(day, self.entries(day), number)

    def build_fact(self, day, entries, number):
        weight = next((e.data["value"] for e in entries if e.kind == "weight"), None)
        return DailyFact(
            number,
            self.food_total(entries).kcal,
            any(e.kind == "food" for e in entries),
            day.status,
            (day.historical_target or {}).get("kcal"),
            weight,
            (self.end_of(day) - day.start) / timedelta(days=1),
        )

    def completed(self, count, *, at=None, since=None):
        cursor = self.day_at(at or self.now)
        result = []
        for _ in range(count):
            previous = self.adjacent(cursor, -1)
            if previous.id == cursor.id or since and previous.start < since:
                break
            result.append(self.close_day(previous))
            cursor = previous
        return list(reversed(result))

    def require_measurement(self, kind, value):
        validate_measurement(kind, value)
        if kind == "weight" and not self.can_weigh:
            raise RuleError("Запись веса сейчас недоступна.")
        if kind == "height" and self.profile_review_required:
            raise RuleError("Запись роста сейчас недоступна.")

    def observe_correction(self, day):
        period = self.account.observation
        if (
            not period.get("start")
            or day.start < datetime.fromisoformat(period["start"])
            or self.end_of(day) > self.now
        ):
            return
        window_start = self.day_at(self.now).start - timedelta(days=OBSERVATION_WINDOW + 1)
        # Invalidate checks whose actual input window includes this edited day.
        for row in self.db.scalars(
            self.records("check").where(
                Record.created >= day.start,
                Record.created <= day.start + timedelta(days=OBSERVATION_WINDOW + 2),
            )
        ):
            start = row.data.get("window_start_at")
            end = row.data.get("window_end_at")
            if (
                start
                and end
                and datetime.fromisoformat(start) <= day.start < datetime.fromisoformat(end)
            ):
                row.data = {**row.data, "invalidated": True}
                if period.get("published") == row.id:
                    period = {**period, "estimate": None, "published": None}
        if day.start >= window_start:
            period = {**period, "data_version": period.get("data_version", 0) + 1, "dirty": True}
        self.account.observation = period

    def measure(self, day, kind, value, expected=None, *, check_target=True):
        self.require_measurement(kind, value)
        day = self.owned(Day, day.id)
        row = next((e for e in self.entries(day) if e.kind == kind), None)
        if expected is not None and expected != (row.version if row else 0):
            raise RuleError("Измерение изменилось. Откройте его снова.")
        if row is None:
            row = Entry(
                id=uid(),
                owner=self.owner,
                day=day.id,
                kind=kind,
                confirmed=self.now,
                config=day.config,
                data={"value": value},
            )
            self.db.add(row)
        elif row.data["value"] != value:
            row.version += 1
            row.data = {"value": value}
            row.confirmed = self.now
        else:
            return row
        if kind == "weight":
            self.observe_correction(day)
            if check_target and self.account.active_target and not self.target():
                self.clear_active_target()
        return row

    def open_drafts(self):
        rows = self.db.scalars(
            select(Draft)
            .where(Draft.owner == self.owner, Draft.state == "open")
            .order_by(Draft.updated.desc(), Draft.id.desc())
        ).all()
        for draft in rows:
            if draft.updated + DRAFT_TTL <= self.now:
                self.cancel(draft)
        return [draft for draft in rows if draft.state == "open"]

    def draft(self, kind, **data):
        if kind == "food":
            data.setdefault("meal_started", self.now.isoformat())
        row = Draft(id=uid(), owner=self.owner, kind=kind, updated=self.now, data=data)
        self.db.add(row)
        self.db.flush()
        return row

    def edit_draft(self, draft, **changes):
        draft.data = {**draft.data, **changes}
        draft.version += 1
        draft.updated = self.now

    def cancel(self, draft):
        if draft.state == "open":
            draft.state = "canceled"
            reservation = draft.data.get("reservation")
            workflow = draft.data.get("workflow")
            if draft.data.get("mini"):
                draft.data = {}
            self.release_food_reservation(reservation)
            self.release_mini_source(workflow)

    def manual_target_draft(self, pins):
        self.require_personal()
        if self.age_review_pending:
            raise RuleError("Сначала проверьте настройки расчёта в профиле.")
        target, details = self.target_plan(pins=pins)
        return self.draft(
            "target",
            target=target.model_dump(),
            pins=pins,
            base=self.account.active_target,
            profile=self.account.profile_version,
            source="manual" if pins else "calculated",
            **details,
        )

    def reserve_food(self, key):
        current = self.record("quota", key)
        if current and current.data["state"] != "released":
            return current
        window = timedelta(hours=self.settings.food_quota_hours)
        used = [
            datetime.fromisoformat(r.data["reserved_at"]) if "reserved_at" in r.data else r.created
            for r in self.db.scalars(
                self.records("quota").where(Record.created > self.now - window)
            )
            if r.data["state"] != "released"
        ]
        limit = effective_limit(self.db, self.settings, "food_quota")
        if len(used) >= limit:
            if limit:
                reset = (sorted(used)[len(used) - limit] + window).astimezone(
                    ZoneInfo(self.config_at(self.now).zone)
                )
                when = f" Следующая попытка — в {reset:%H:%M} по местному времени."
            else:
                when = ""
            raise RuleError(f"Лимит распознаваний исчерпан.{when}")
        data = {"reserved_at": self.now.isoformat(), "state": "reserved"}
        if current:
            current.data = data
            current.created = self.now
            return current
        return self.record("quota", key, data)

    def release_mini_source(self, key):
        if (
            key
            and not self.db.scalar(
                select(Draft.id)
                .where(
                    Draft.owner == self.owner,
                    Draft.state == "open",
                    Draft.data["workflow"].as_string() == key,
                )
                .limit(1)
            )
            and (source := self.record("mini_source", key))
        ):
            self.db.delete(source)

    def release_food_reservation(self, key):
        if key and not self.db.scalar(
            select(Draft.id)
            .where(
                Draft.owner == self.owner,
                Draft.state == "open",
                Draft.updated > self.now - DRAFT_TTL,
                Draft.data["reservation"].as_string() == key,
            )
            .limit(1)
        ):
            self.finish_reservation(key, "released")

    def finish_reservation(self, key, state):
        if key and (row := self.record("quota", key)) and row.data["state"] == "reserved":
            row.data = {**row.data, "state": state}

    def new_food(self, foods, *, day=None, reservation=None, meal=None):
        self.require_diary()
        current = self.resolve_day(day, clarify=True)
        return self.draft(
            "food",
            items=[f.snapshot() for f in foods],
            day=current.id,
            reservation=reservation,
            meal=meal,
        )

    def record_food(self, items, *, day, meal=None, meal_period=None):
        self.require_diary()
        result = {"day": day.id, "ids": [], "prompt": None}
        for raw in items:
            snapshot = Food.from_snapshot(raw).snapshot()
            if meal_period is not None:
                snapshot["meal_period"] = meal_period
            row = Entry(
                id=uid(),
                owner=self.owner,
                day=day.id,
                config=day.config,
                kind="food",
                confirmed=self.now,
                data=snapshot,
            )
            self.db.add(row)
            result["ids"].append(row.id)
            if offer := self.offer_meal(row.data):
                result.setdefault("offers", []).append(offer.key)
        self.observe_correction(day)
        if meal and meal.owner == self.owner:
            meal.uses += 1
            meal.data = {**meal.data, "last_used": self.now.isoformat()}
        return result

    def new_measure(self, kind, value, *, day=None):
        self.require_diary()
        self.require_measurement(kind, value)
        selected = self.resolve_day(day)
        old = next((e for e in self.entries(selected) if e.kind == kind), None)
        return self.draft(
            "measure",
            metric=kind,
            value=value,
            day=selected.id,
            versions={selected.id: old.version if old else 0},
        )

    def log_weight(self, value, *, day=None):
        """Record a new measurement or return a versioned replacement preview."""
        self.require_diary()
        selected = self.owned(Day, day.id) if isinstance(day, Day) else self.resolve_day(day)
        if any(entry.kind == "weight" for entry in self.entries(selected)):
            return self.new_measure("weight", value, day=selected.id)
        entry = self.measure(selected, "weight", value, expected=0)
        self.db.flush()
        return entry

    def new_move(self, entry_id, day_id):
        self.require_diary()
        row = self.owned(Entry, entry_id)
        day = self.resolve_day(day_id, clarify=True)
        if row.day == day.id:
            raise RuleError("Запись уже относится к этому дню.")
        replacement = None
        if row.kind != "food":
            self.require_measurement(row.kind, row.data["value"])
            previous = next((entry for entry in self.entries(day) if entry.kind == row.kind), None)
            if previous:
                replacement = {
                    "id": previous.id,
                    "version": previous.version,
                    "value": previous.data["value"],
                }
        return self.draft(
            "move", entry=row.id, base=row.version, day=day.id, replacement=replacement
        )

    def confirm(self, key, version):
        draft = self.owned(Draft, key)
        if draft.state == "confirmed":
            return draft.data["result"]
        if (
            draft.state != "open"
            or draft.version != version
            or draft.updated + DRAFT_TTL <= self.now
        ):
            raise RuleError("Черновик устарел. Откройте текущий экран.")
        self.require_diary()
        data = draft.data
        if data.get("ambiguous"):
            raise RuleError("Сначала выберите день.")
        if (
            data.get("processing")
            or data.get("pending")
            or data.get("question")
            or data.get("manual_input")
        ):
            raise RuleError("Сначала заполните недостающие данные.")
        if data.get("unchanged"):
            raise RuleError("Укажите, что хотите изменить.")
        day = self.resolve_day(data.get("day"))
        result = {"day": day.id, "ids": [], "prompt": None}
        if draft.kind == "food":
            if not data.get("items") or data.get("question") or data.get("pending"):
                raise RuleError("Сначала заполните недостающие данные.")
            meal = self.db.get(SavedMeal, data["meal"]) if data.get("meal") else None
            result = self.record_food(
                data["items"], day=day, meal=meal, meal_period=data.get("meal_period")
            )
        elif draft.kind == "measure":
            metric = data["metric"]
            if metric == "height" and not (
                self.profile and self.profile.age(self.today) in range(14, 19)
            ):
                raise RuleError("Запись роста недоступна для этого профиля.")
            row = self.measure(day, metric, data["value"], data["versions"].get(day.id, 0))
            result["ids"].append(row.id)
        elif draft.kind in ("edit", "move", "delete_entry"):
            row = self.owned(Entry, data["entry"])
            if row.kind != "food":
                self.require_measurement(row.kind, row.data["value"])
            if row.version != data["base"]:
                raise RuleError("Запись изменилась. Откройте её снова.")
            if draft.kind == "edit" and row.kind != "food":
                raise RuleError("Откройте запись веса или роста, чтобы исправить измерение.")
            self.observe_correction(self.owned(Day, row.day))
            if draft.kind == "delete_entry":
                self.db.delete(row)
            elif draft.kind == "move":
                if row.kind != "food":
                    self.require_measurement(row.kind, row.data["value"])
                    previous = next((e for e in self.entries(day) if e.kind == row.kind), None)
                    replacement = data.get("replacement")
                    if previous is not None:
                        if (
                            not replacement
                            or (previous.id, previous.version)
                            != (replacement["id"], replacement["version"])
                            or previous.id == row.id
                        ):
                            raise RuleError(
                                "Измерение в выбранный день изменилось. Выберите дату снова."
                            )
                        self.db.delete(previous)
                        self.db.flush()
                    elif replacement:
                        raise RuleError(
                            "Измерение в выбранный день изменилось. Выберите дату снова."
                        )
                row.day, row.config, row.version = day.id, day.config, row.version + 1
                self.observe_correction(day)
            else:
                snapshot = Food.from_snapshot(data["items"][0]).snapshot()
                if meal_period := data.get("meal_period", row.data.get("meal_period")):
                    snapshot["meal_period"] = meal_period
                row.data = snapshot
                row.version += 1
            result["ids"].append(row.id)
            if row.kind == "weight" and self.account.active_target and not self.target():
                self.clear_active_target()
        elif draft.kind == "target":
            self.require_personal()
            if self.age_review_pending:
                raise RuleError("Сначала проверьте настройки расчёта для вашего возраста.")
            if (
                self.account.active_target != data["base"]
                or self.account.profile_version != data["profile"]
            ):
                raise RuleError("Цель или профиль изменились. Откройте новый расчёт.")
            if data.get("proposal") and not self.proposal_valid(data):
                raise RuleError("Оценка обновилась. Откройте новый расчёт.")
            target = Target.model_validate(data["target"])
            if goal_profile := data.get("goal_profile"):
                self.confirm_profile(ProfileData.model_validate(goal_profile), target, data["pins"])
            else:
                self.set_target(
                    target,
                    data["pins"],
                    data["source"],
                    maintenance=(
                        data["observed_maintenance"]
                        if "observed_maintenance" in data
                        else data.get("observed")
                        if data.get("proposal")
                        else None
                    ),
                )
        elif draft.kind == "settings":
            self.apply_settings(data)
        elif draft.kind == "meal":
            if meal := self.apply_meal(data):
                result["meal_name"] = meal.data["name"]
        else:
            raise RuleError("Сначала завершите черновик.")
        self.db.flush()
        draft.state = "confirmed"
        draft.data = {"result": result}
        self.finish_reservation(data.get("reservation"), "charged")
        self.release_mini_source(data.get("workflow"))
        return result

    def meal_offer_open(self, offer):
        return (
            offer.data["status"] == "pending"
            and offer.created > self.now - timedelta(days=7)
            and not self.has_matching_meal(offer.data["food"])
        )

    def has_matching_meal(self, snapshot):
        return any(
            self.same_meal(snapshot, meal.data)
            for meal in self.db.scalars(select(SavedMeal).where(SavedMeal.owner == self.owner))
        )

    def offer_meal(self, snapshot):
        if self.has_matching_meal(snapshot):
            return None
        week = self.now - timedelta(days=7)
        cutoff = week
        threshold = 4
        for offer in self.db.scalars(self.records("meal_offer").order_by(Record.created.desc())):
            if not self.same_meal(snapshot, offer.data["food"]):
                continue
            if offer.data["status"] == "pending" and offer.created > week:
                return None
            if offer.data["status"] in ("declined", "deleted"):
                threshold = 10
                answered = offer.data.get("answered")
                cutoff = max(
                    cutoff, datetime.fromisoformat(answered) if answered else offer.created
                )
        count = 0
        for entry in self.db.scalars(
            select(Entry).where(
                Entry.owner == self.owner,
                Entry.kind == "food",
                Entry.confirmed > cutoff,
                Entry.confirmed <= self.now,
            )
        ):
            if self.same_meal(snapshot, entry.data):
                count += 1
                if count >= threshold:
                    return self.record("meal_offer", uid(), {"food": snapshot, "status": "pending"})
        return None

    @staticmethod
    def same_meal(first, second):
        a, b = (Food.from_snapshot(raw).canonical_basis() for raw in (first, second))
        if meal_name_key(a.name) != meal_name_key(b.name) or a.basis_unit != b.basis_unit:
            return False
        for key, floor in zip(METRICS, (5, 0.5, 0.5, 0.5)):
            unit = 1 if a.basis_unit == "serving" else 100
            x = getattr(a.basis, key) * unit / a.basis_amount
            y = getattr(b.basis, key) * unit / b.basis_amount
            if abs(x - y) > max(floor, 0.05 * max(x, y)):
                return False
        return True

    @staticmethod
    def food_identity(food):
        def attributes(item):
            return [
                " ".join(item.name.casefold().replace("ё", "е").split()),
                item.basis_unit,
                [round(value / item.basis_amount, 3) for value in item.basis.model_dump().values()],
                item.density,
                item.serving_mass,
            ]

        value = json.dumps(attributes(food.canonical_basis()), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(value.encode()).hexdigest()

    def apply_meal(self, data):
        row = self.owned(SavedMeal, data["meal_id"]) if data.get("meal_id") else None
        if row and row.version != data["base"]:
            raise RuleError("Блюдо изменилось. Откройте его снова.")
        if row and data.get("delete"):
            for offer in self.db.scalars(self.records("meal_offer")):
                if offer.data["status"] == "pending" and self.same_meal(
                    row.data, offer.data["food"]
                ):
                    offer.data = {**offer.data, "status": "withdrawn"}
            self.record(
                "meal_offer",
                uid(),
                {"food": row.data, "status": "deleted", "answered": self.now.isoformat()},
            )
            self.db.delete(row)
            return
        foods = [Food.from_snapshot(value) for value in data.get("items", ())]
        if not foods:
            raise RuleError("Добавьте состав блюда.")
        name = (data.get("name") or "").strip()
        if len(foods) > 1:
            food = Food(
                name=name or "Сохранённое блюдо",
                amount=1,
                unit="serving",
                basis_amount=1,
                basis_unit="serving",
                basis=Nutrition.total([item.actual() for item in foods]),
                serving_mass=sum(item.amount for item in foods)
                if all(item.unit == "g" for item in foods)
                else None,
                ingredients=foods,
            )
        else:
            food = foods[0].change(name=name) if name else foods[0]
        snapshot = {
            **food.snapshot(),
            "recipe": data.get("recipe") or (row.data.get("recipe") if row else None),
        }
        if row:
            row.data = {**snapshot, "last_used": row.data.get("last_used")}
            row.version += 1
        else:
            row = SavedMeal(id=uid(), owner=self.owner, data=snapshot)
            self.db.add(row)
        return row

    def apply_settings(self, data):
        settings = self.account.settings
        if "weight_gap" in data:
            if not isinstance(data["weight_gap"], bool):
                raise RuleError("Выберите настройку напоминания.")
            if self.profile_review_required:
                raise RuleError("Напоминания о взвешивании недоступны.")
            self.account.settings = {**self.account.settings, "weight_gap": data["weight_gap"]}
        if "clock" in data:
            zone, minute = data["clock"]
            if type(minute) is not int or not 0 <= minute < 1440:
                raise RuleError("Проверьте время начала дня.")
            previous = self.account.profile
            if (zone, minute) != (previous.get("zone"), previous.get("boundary_minute", 240)):
                self.set_clock(zone, minute)
                self.account.profile = {**previous, "zone": zone, "boundary_minute": minute}
                self.account.profile_version += 1
        if "schedule" in data:
            key, value = data["schedule"]
            if key == "report":
                self.require_personal()
                if not self.weight_recording:
                    raise RuleError("Отчёты недоступны, пока запись веса отключена.")
                if value.get("period") not in (0, 7, 14):
                    raise RuleError("Выберите еженедельный отчёт или отчёт раз в две недели.")
                enabled = bool(value["period"])
                if enabled and value.get("weekday") not in range(7):
                    raise RuleError("Укажите день недели для отчёта.")
            elif key == "weight":
                if not getattr(self, "can_weigh", True):
                    raise RuleError("Напоминания о взвешивании недоступны.")
                enabled = value.get("enabled") is True
                days = value.get("weekdays", list(range(7)))
                if enabled and (not days or any(day not in range(7) for day in days)):
                    raise RuleError("Укажите дни для напоминаний.")
            else:
                raise RuleError("Это напоминание недоступно.")
            if enabled and (
                value.get("hour") not in range(24) or value.get("minute") not in range(60)
            ):
                raise RuleError("Проверьте время.")
            settings = self.account.settings
            last = settings.get(key, {}).get("last")
            self.account.settings = {
                **settings,
                key: {**value, "since": self.now.isoformat(), "last": last, "after": last},
            }
        if "diagnostics" in data:
            self.account.settings = {**self.account.settings, "diagnostics": data["diagnostics"]}
            if not data["diagnostics"]:
                self.db.execute(
                    delete(Record).where(Record.owner == self.owner, Record.kind == "diagnostic")
                )
        if "weight_recording" in data:
            enabled = data["weight_recording"]
            if not isinstance(enabled, bool):
                raise RuleError("Выберите, записывать ли вес.")
            if self.profile_review_required:
                raise RuleError("Запись веса сейчас недоступна.")
            if enabled != self.weight_recording:
                self.account.settings = {**self.account.settings, "weight_recording": enabled}
                if enabled:
                    self.restart_observation()
                    if schedule := self.account.settings.get("report"):
                        self.account.settings = {
                            **self.account.settings,
                            "report": {**schedule, "since": self.now.isoformat(), "after": None},
                        }
                else:
                    for job in self.db.scalars(
                        select(Job).where(
                            Job.owner == self.owner, Job.status.in_(("ready", "running", "sending"))
                        )
                    ):
                        if job.kind in ("report", "proposal", "reminder") or (
                            job.data.get("background", {}).get("reminder")
                        ):
                            job.status, job.data = "canceled", {}
                    for draft in self.open_drafts():
                        if draft.kind == "measure" or draft.data.get("proposal"):
                            self.cancel(draft)
        if "risk" in data:
            raise RuleError("Обновите приложение и откройте профиль снова.")

    def set_intake_status(self, key, status):
        self.require_personal()
        if status not in (None, "incomplete", "complete"):
            raise RuleError("Уточните статус записей за день.")
        day = self.close_day(self.owned(Day, key))
        if not day.closed:
            raise RuleError("День ещё не завершён.")
        if day.status != status:
            day.status = status
            self.observe_correction(day)

    def answer_prompt(self, key, answer):
        self.require_personal()
        if answer not in ("complete", "incomplete"):
            raise RuleError("Выберите «Да» или «Нет».")
        day = self.owned(Day, key)
        if not day.prompt or not day.closed:
            raise RuleError("Вопрос об этом дне недоступен.")
        if day.status is None:
            self.set_intake_status(key, answer)

    def yesterday_completeness(self, *, repeat_pending=False, offer_new=True):
        """Optional prompt for the immediately previous logical day.

        The Mini App retains an unanswered prompt across sessions. The default
        remains the legacy one-time offer; neither path changes eligibility.
        """
        if self.mode == "tracker":
            return None
        day = self.close_day(self.adjacent(self.day_at(self.now), -1))
        if day.status is not None or not day.closed:
            return None
        if day.prompt:
            return day if repeat_pending else None
        if not offer_new or not self.fact(day).below_target(50):
            return None
        day.prompt = {"shown": self.now.isoformat()}
        return day

    def adaptive_profile(self):
        if not self.weight_recording or self.age_review_pending or self.mode != "standard":
            return None
        profile = self.effective_profile()
        try:
            parameters(
                profile,
                self.today,
                maintenance=None,
                synthetic=self.settings.synthetic,
                allow_reached=True,
                existing=True,
            )
        except RuleError:
            return None
        return profile

    def daily_check(self):
        profile = self.adaptive_profile()
        if profile is None:
            return None
        period = self.account.observation
        if tuple(period.get("age_group", ())) != self.age_group(self.profile):
            self.restart_observation()
            return None
        initial = period.get("initial")
        if initial is None:
            return None
        current = self.day_at(self.now)
        start = datetime.fromisoformat(period["start"])
        if current.start - start < timedelta(days=FIRST_OBSERVATION_DAYS, hours=-2):
            return None
        same_method = period.get("method") == ADULT_METHOD
        dirty = period.get("dirty") or not same_method
        previous_check = datetime.fromisoformat(period.get("checked_until", period["start"]))
        if not dirty and current.start - previous_check < timedelta(
            days=OBSERVATION_CADENCE, hours=-2
        ):
            return None
        window = self.completed(OBSERVATION_WINDOW, since=start)
        if not window:
            return None
        last = window[-1]
        version = period.get("data_version", 0)
        key = f"{period['id']}:{last.id}:{ADULT_METHOD}:{version}"
        if self.record("check", key):
            return None
        by_day = self.entries_for_days(window)
        origin = window[0].start
        facts = [
            self.build_fact(day, by_day[day.id], (day.start - origin) / timedelta(days=1))
            for day in window
        ]
        if not dirty and (previous_weight := period.get("checked_weight_at")):
            after = datetime.fromisoformat(previous_weight)
            if (
                sum(day.start > after and fact.valid_weight for day, fact in zip(window, facts))
                < NEW_WEIGHTS
            ):
                return None
        observed = self.learned_maintenance(self.profile)
        result = {
            "end": last.id,
            "end_label": last.label,
            "start": window[0].id,
            "window_start_at": origin.isoformat(),
            "window_end_at": current.start.isoformat(),
            "profile": self.account.profile_version,
            "method": ADULT_METHOD,
            "data_version": version,
            **estimate_expenditure(
                facts,
                prior=initial,
                current=observed or initial,
                bounds=expenditure_limits(profile, self.today),
            ),
        }
        row = self.record("check", key, result)
        updates = {
            "last": row.id,
            "method": ADULT_METHOD,
            "dirty": False,
            "checked_until": current.start.isoformat(),
        }
        if not same_method:
            updates.update(estimate=None, published=None, checked_weight_at=None)
        if "estimate" in result:
            weight_at = origin + timedelta(days=result["last_weight"])
            updates.update(
                estimate=result["estimate"],
                published=row.id,
                checked_weight_at=weight_at.isoformat(),
            )
        self.account.observation = {**period, **updates}
        return row

    def proposal_valid(self, data):
        if self.age_review_pending:
            return False
        if self.account.active_target != data.get(
            "base"
        ) or self.account.profile_version != data.get("profile"):
            return False
        if data.get("goal_profile"):
            return self.goal_reached()
        period = self.account.observation
        latest = self.published_observation()
        return (
            latest is not None
            and latest.id == period.get("last")
            and latest.id == data.get("check")
            and latest.data["estimate"] == data.get("observed")
            and latest.data.get("data_version", 0) == period.get("data_version", 0)
            and period["id"] == data.get("observation_period")
        )

    def proposal(self, *, change_calorie_pin=False):
        self.require_personal()
        if self.age_review_pending:
            return None
        if self.adaptive_profile() is None and not self.goal_reached():
            return None
        period = self.account.observation
        check = self.published_observation()
        current = self.target()
        pins = self.target_preferences()
        goal_reached = self.goal_reached() and not change_calorie_pin
        if "kcal" in pins and not (change_calorie_pin or goal_reached):
            return None
        if change_calorie_pin and "kcal" not in pins:
            return None
        if not goal_reached and (
            check is None
            or check.id != period.get("last")
            or check.data.get("data_version", 0) != period.get("data_version", 0)
        ):
            return None
        profile = self.profile
        if goal_reached:
            profile = profile.model_copy(
                update={"goal": "maintain", "pace": None, "goal_weight": None, "goal_months": None}
            )
        observed = self.learned_maintenance(profile) if goal_reached else check.data["estimate"]
        if change_calorie_pin:
            pins.pop("kcal")
        try:
            target, details = self.target_plan(
                profile,
                maintenance=observed,
                pins=pins,
                step_from=current.kcal
                if current and not (change_calorie_pin or goal_reached)
                else None,
            )
        except RuleError:
            return None
        if current and not goal_reached:
            if abs(target.kcal - current.kcal) < PROPOSAL_DEADBAND:
                return None
            expected_direction = 1 if target.kcal > current.kcal else -1
            for alternative in ("estimate_low", "estimate_high"):
                try:
                    alternative_target, _ = self.target_plan(
                        profile, maintenance=check.data.get(alternative, observed), pins=pins
                    )
                except RuleError:
                    return None
                if (
                    alternative_target.kcal - current.kcal
                ) * expected_direction < PROPOSAL_DEADBAND:
                    return None
        base_key = f"{self.account.profile_version}:{current.id if current else '-'}"
        key = f"{period.get('id', '-')}:{base_key}:{target.kcal}:{int(change_calorie_pin)}"
        recent = self.db.scalars(
            self.records("proposal").where(Record.created >= self.now - timedelta(days=28))
        )
        if not change_calorie_pin and any(
            item.data.get("dismissed")
            and item.data.get("base") == base_key
            and abs(item.data.get("kcal", 0) - target.kcal) < PROPOSAL_DEADBAND
            for item in recent
        ):
            return None
        existing = self.record("proposal", key)
        if existing:
            draft = self.db.get(Draft, existing.data["draft"])
            if (
                draft
                and draft.state == "open"
                and draft.updated + DRAFT_TTL > self.now
                and (goal_reached or self.proposal_valid(draft.data))
            ):
                return draft
        if change_calorie_pin:
            pins["kcal"] = target.kcal
        draft = self.draft(
            "target",
            target=target.model_dump(),
            pins=pins,
            base=self.account.active_target,
            profile=self.account.profile_version,
            check=check.id if check and not goal_reached else None,
            source="observed" if not goal_reached else "calculated",
            proposal=key,
            observed=observed,
            previous=self.target_values(current),
            observation_period=period.get("id"),
            goal_profile=profile.model_dump(mode="json") if goal_reached else None,
            **details,
        )
        metadata = {
            "draft": draft.id,
            "base": base_key,
            "kcal": target.kcal,
            "issued": self.now.isoformat(),
        }
        if existing:
            existing.data = metadata
        else:
            self.record("proposal", key, metadata)
        return draft

    def export_data(self):
        """Export structured diary data, not pilot feedback, diagnostics or survey answers."""
        days = self.db.scalars(select(Day).where(Day.owner == self.owner).order_by(Day.start)).all()
        entries = self.entries_for_days(days)
        return {
            "profile": self.account.profile,
            "settings": {
                key: value
                for key, value in self.account.settings.items()
                if key
                in (
                    "report",
                    "weight",
                    "weight_recording",
                    "weight_gap",
                    "diagnostics",
                    "appearance",
                    "meal_plan",
                )
            },
            "diary": [
                {
                    "date": day.label,
                    "start": day.start.isoformat(),
                    "target": day.historical_target,
                    "completeness": day.status,
                    "entries": [
                        {"kind": row.kind, "data": row.data, "version": row.version}
                        for row in entries[day.id]
                    ],
                }
                for day in days
                if entries[day.id] or day.status
            ],
            "manual_preferences": self.target_preferences(),
            "targets": [
                {
                    "since": row.effective.isoformat(),
                    **self.target_values(row),
                    "source": row.details["source"],
                    "manual": row.details.get("pins", {}),
                }
                for row in self.db.scalars(
                    select(TargetVersion)
                    .where(TargetVersion.owner == self.owner)
                    .order_by(TargetVersion.effective)
                )
            ],
            "saved_meals": [
                row.data
                for row in self.db.scalars(select(SavedMeal).where(SavedMeal.owner == self.owner))
            ],
            "reports": [row.data for row in self.db.scalars(self.records("report"))],
        }

    def clear(self, *, restoration=False):
        if not restoration:
            self.require_diary()
            self.log_deletion("diary")
        # Close existing days before dropping actuals; keep their chronological identities for quotas.
        for day in self.db.scalars(select(Day).where(Day.owner == self.owner)):
            day.status, day.prompt = None, {}
        self.db.execute(delete(Entry).where(Entry.owner == self.owner, Entry.kind != "height"))
        self.db.execute(delete(Draft).where(Draft.owner == self.owner))
        self.db.execute(
            delete(Record).where(
                Record.owner == self.owner,
                Record.kind.in_(
                    (
                        "check",
                        "proposal",
                        "proposal_notice",
                        "report",
                        "diagnostic",
                        "mini_diagnostic",
                        "mini_receipt",
                        "mini_batch",
                        "mini_source",
                        "frequent",
                        "meal_offer",
                        "notification",
                    )
                ),
            )
        )
        for reservation in self.db.scalars(self.records("quota")):
            if reservation.data["state"] == "reserved":
                reservation.data = {**reservation.data, "state": "released"}
        # Survey participation is independent of diary contents. Carry only
        # notices that have never been claimed across the generation change.
        # A claimed send (or a restored snapshot) may already have reached
        # Telegram; its durable notice marker must prevent a repeat.
        notices = (
            []
            if restoration
            else list(
                self.db.scalars(
                    select(Job).where(
                        Job.owner == self.owner,
                        Job.generation == self.account.generation,
                        Job.kind == "mini_survey_notice",
                        Job.status == "ready",
                        Job.attempts == 0,
                    )
                )
            )
        )
        self.db.execute(
            delete(Job).where(Job.owner == self.owner, Job.id.not_in([job.id for job in notices]))
        )
        self.account.generation = uid()
        for job in notices:
            job.generation = self.account.generation
        self.account.questionnaire = None
        existing = self.target()
        self.restart_observation()
        if existing and existing.details["source"] != "manual":
            try:
                target, _ = self.target_plan(pins=existing.details["pins"])
            except RuleError:
                return
            self.set_target(target, existing.details["pins"], "calculated")

    def log_deletion(self, operation):
        secret = self.settings.deletion_secret.get_secret_value() or "synthetic-ledger"
        from nutrium.ops import write_deletion

        key = account_key(self.owner, secret)
        try:
            write_deletion(
                self.settings.deletion_journal,
                key,
                self.now,
                operation,
                require_existing=not self.settings.synthetic,
            )
        except OSError as error:
            logging.getLogger(__name__).error(
                "Deletion journal write failed operation=%s errno=%s", operation, error.errno
            )
            raise RuleError("Удаление не удалось. Попробуйте позже.") from error
        self.db.add(Deletion(account_key=key, cutoff=self.now, operation=operation))

    def delete_account(self):
        self.log_deletion("account")
        self.db.delete(self.account)


class AmbiguousDay(RuleError):
    def __init__(self, matches):
        super().__init__("У этой даты несколько дней. Выберите нужный.")
        self.matches = matches
