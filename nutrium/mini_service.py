"""Presentation-independent Mini App operations over the existing diary core."""

import base64
import hashlib
import json
import math
from calendar import monthrange
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from secrets import choice
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from nutrium import weekly_survey
from nutrium.activity import VERSION as ACTIVITY_VERSION
from nutrium.analytics import energy_status, history_series
from nutrium.application import DRAFT_TTL, meal_name_key, uid
from nutrium.domain import Food, ProfileData, RuleError, Target, boundary, diary_label, eer
from nutrium.integrations import image_data
from nutrium.meal_plan import meal_assignment, meal_plan, period_at, validate_meal_plan
from nutrium.mini_diagnostics import DESIGNS, sanitize_diagnostics
from nutrium.policy import AGE_COPY, SCOPE_VERSION, TRACKER_COPY, plan_target, validate_profile
from nutrium.recognition import label_energy_notice
from nutrium.scheduling import (
    next_report,
    release_report,
    report_preview,
    report_source,
    request_report,
)
from nutrium.storage import Day, Draft, Entry, Job, Record, SavedMeal, TimeSetting, effective_limit

METRICS = ("kcal", "protein", "fat", "carbs")
UPDATE_NOTICE = "weekly-report"
PROFILE_PREVIEW_POLICY = 3


def flat(raw):
    food = Food.from_snapshot(raw).change(ingredients=[]).canonical_basis()
    result = food.snapshot()
    result.pop("ingredients")
    return result


def repeated_portion(row, data):
    food = Food.from_snapshot(flat(row.data))
    if "item_count" in data:
        count = data["item_count"]
        if (
            "amount" in data
            or not food.item_count
            or type(count) is not int
            or not 1 <= count <= 1000
        ):
            raise RuleError("Укажите корректное количество штук.")
        if count != food.item_count:
            food = food.change(amount=food.amount * count / food.item_count, item_count=count)
    elif "amount" in data:
        amount = data["amount"]
        if isinstance(amount, bool) or not isinstance(amount, (int, float)):
            raise RuleError("Укажите корректное количество.")
        if amount != food.amount:
            food = food.change(amount=amount, item_count=None)
    return food


def edited_label_source(row, items):
    """Keep the explicit editor values authoritative for later recognition."""
    source = row.data.get("label_source")
    if not source or len(items) != 1:
        return None
    (item,) = items
    previous_items = row.data.get("items", [])
    previous = flat(previous_items[0]) if len(previous_items) == 1 else {}
    portion = {"amount": item["amount"], "unit": item["unit"], "count": item.get("item_count")}
    same_basis = all(
        item[key] == previous.get(key) for key in ("name", "basis_amount", "basis_unit")
    )
    if any(value != source.get(key) for key, value in portion.items()):
        portion.update(packages_consumed=None, target_nutrient=None, target_amount=None)
    if same_basis and all(
        item.get(key) == previous.get(key) for key in ("basis", "density", "serving_mass")
    ):
        return {**source, **portion}

    known = {
        "name": item["name"],
        "basis_amount": item["basis_amount"],
        "basis_unit": item["basis_unit"],
        "nutrition": item["basis"],
        "nutrition_source": "user",
        "density": item.get("density"),
        "serving_mass": item.get("serving_mass"),
        **portion,
    }
    if item["name"] == source["name"]:
        for key in ("package_mass", "package_volume", "serving_volume", "serving_pieces"):
            known[key] = source.get(key)
    if same_basis:
        known["estimated_fields"] = [
            key
            for key in source.get("estimated_fields", [])
            if item["basis"][key] == previous["basis"][key]
        ]
        conflict = source.get("energy_conflict") or {}
        if conflict.get("used") and item["basis"]["kcal"] == previous["basis"]["kcal"]:
            known["energy_conflict"] = conflict
    return known


def ranked_meals(app):
    """Rank templates by exponentially decayed matching diary records."""
    meals = list(app.db.scalars(select(SavedMeal).where(SavedMeal.owner == app.owner)))
    if not meals:
        return []
    half_life = timedelta(days=14)
    scores = dict.fromkeys((meal.id for meal in meals), 0.0)
    by_name = {}
    for meal in meals:
        by_name.setdefault(meal_name_key(meal.data["name"]), []).append(meal)
    for entry in app.db.scalars(
        select(Entry).where(
            Entry.owner == app.owner,
            Entry.kind == "food",
            Entry.confirmed >= app.now - 6 * half_life,
            Entry.confirmed <= app.now,
        )
    ):
        weight = 2 ** (-(app.now - entry.confirmed) / half_life)
        for meal in by_name.get(meal_name_key(entry.data["name"]), ()):
            if app.same_meal(meal.data, entry.data):
                scores[meal.id] += weight
    return sorted(meals, key=lambda meal: (-scores[meal.id], meal.data["name"].casefold(), meal.id))


def day_info(day):
    return {
        "id": day.id,
        "date": day.label,
        "start": day.start.isoformat(),
        "closed": day.closed,
        "status": day.status,
    }


def report_view(row):
    return {
        **row.data,
        "source": report_source(row),
        "id": row.id,
        "created": row.created.astimezone(UTC).isoformat(),
    }


def select_day(app, key=None):
    if key and "T" in key:
        instant = datetime.fromisoformat(key)
        if instant.tzinfo is None:
            raise RuleError("Выберите день дневника.")
        day = app.day_at(instant)
        if day.start != instant:
            raise RuleError("День изменился. Обновите календарь.")
        return day
    return app.resolve_day(key, clarify=True)


def diary(app, key=None):
    app.require_diary()
    day = app.close_day(select_day(app, key))
    today = app.day_at(app.now)
    rows = app.entries(day)
    clock = app.owned(TimeSetting, day.config)
    end = app.end_of(day)
    target = day.historical_target if day.closed else app.target_values(app.target())
    plan = meal_plan(app.account.settings)
    periods = sorted(plan["periods"], key=lambda period: period["start"]) if plan["enabled"] else []
    period_ids = {period["id"] for period in periods}
    zone = ZoneInfo(clock.zone)

    def entry_view(row):
        local_time = row.confirmed.astimezone(zone).strftime("%H:%M")
        assignment = row.data.get("meal_period")
        if (
            row.kind == "food"
            and periods
            and (not assignment or assignment.get("id") not in period_ids)
        ):
            period = period_at(periods, local_time)
            assignment = {"id": period["id"], "name": period["name"], "time": local_time}
        return {
            "id": row.id,
            "kind": row.kind,
            "version": row.version,
            "confirmed": row.confirmed.isoformat(),
            "local_time": local_time,
            "within_day": day.start <= row.confirmed < end,
            "data": flat(row.data) if row.kind == "food" else row.data,
            **({"meal_period": assignment} if assignment else {}),
        }

    return {
        **day_info(day),
        "today": today.id,
        "boundary_minute": clock.minute,
        "previous": day_info(app.adjacent(day, -1)),
        "next": day_info(app.adjacent(day, 1)),
        "entries": [entry_view(row) for row in rows if row.kind != "height"],
        "total": app.food_total(rows).model_dump(),
        "target": target,
    }


def draft_view(row, app=None):
    data = {
        key: value
        for key, value in row.data.items()
        if key not in ("media", "audio", "input_text", "request_photos", "correction_groups")
    }
    if app and data.get("day"):
        day = app.db.get(Day, data["day"])
        if day and day.owner == app.owner:
            data["day_info"] = day_info(day)
    if app and data.get("ambiguous"):
        data["ambiguous_days"] = [
            day_info(day)
            for key in data["ambiguous"]
            if key != "invalid" and (day := app.db.get(Day, key)) and day.owner == app.owner
        ]
    if (
        app
        and row.kind == "food"
        and (suggestion := meal_assignment(app, started=data.get("meal_started")))
    ):
        data["meal_suggestion"] = suggestion["id"]
    if "items" in data:
        data["items"] = [flat(item) for item in data["items"]]
    if source := data.get("label_source"):
        # Derive notices from the current values, including after a manual edit.
        # Older drafts may already carry the generated field list.
        prefix = "Приблизительно оценены: "
        notes = [note for note in data.get("uncertainty", []) if not note.startswith(prefix)]
        fields = source.get("estimated_fields", [])
        if (source.get("energy_conflict") or {}).get("used") == "macros":
            fields = [key for key in fields if key != "kcal"]
        if fields:
            names = {"kcal": "калории", "protein": "белки", "fat": "жиры", "carbs": "углеводы"}
            notes.append(prefix + ", ".join(names[key] for key in fields) + ". Проверьте значения.")
        if notice := label_energy_notice(source):
            notes.append(notice)
        data["uncertainty"] = notes
    data["retry_available"] = bool(
        not data.pop("needs_new_input", False)
        and row.data.get("error")
        and (row.data.get("input_text") or row.data.get("media") or row.data.get("audio"))
    )
    return {"id": row.id, "kind": row.kind, "version": row.version, "state": row.state, **data}


def goal_estimate(app, profile, today):
    """Translate a calendar duration into the existing signed pace input."""
    if profile.goal == "maintain" or not profile.goal_weight or not profile.goal_months:
        return None
    effective = app.effective_profile(profile)
    if not effective.weight:
        return None
    delta = profile.goal_weight - effective.weight
    if delta == 0 or (delta < 0) != (profile.goal == "lose"):
        raise RuleError("Желаемый вес не соответствует выбранной цели.")
    month = today.month - 1 + profile.goal_months
    year, month = today.year + month // 12, month % 12 + 1
    end = today.replace(year=year, month=month, day=min(today.day, monthrange(year, month)[1]))
    pace = delta * 7 / (end - today).days
    if abs(pace) > 10:
        raise RuleError("Увеличьте срок или измените желаемый вес.")
    return {"date": end.isoformat(), "pace": pace, "weight": effective.weight}


def profile_preview(app, raw, *, remove_pins=False):
    previous = app.profile
    if not previous and not raw.get("goal"):
        raise RuleError("Выберите цель по весу.")
    profile = ProfileData.model_validate(raw)
    if not profile.birth and not (previous and previous.age_years is not None):
        raise RuleError("Укажите дату рождения.")
    try:
        today = app.today if previous else app.now.astimezone(ZoneInfo(profile.zone)).date()
    except (ValueError, KeyError) as error:
        raise RuleError("Укажите часовой пояс.") from error
    if profile.age(today) is None or profile.age(today) < 14:
        raise RuleError(AGE_COPY)
    # Old clients must not silently turn an affirmative disclosure into a full
    # profile. Only the new questionnaire sends an ordinary, unflagged profile.
    if profile.risk or profile.circumstance_answer == "yes" or not profile.personalization:
        raise RuleError("Обновите приложение и проверьте профиль снова.")
    profile = profile.model_copy(
        update={"risk": None, "circumstance_answer": None, "personalization": True}
    )
    if profile.goal == "maintain":
        profile = profile.model_copy(
            update={"goal_months": None, "goal_weight": None, "pace": None}
        )
    elif not profile.goal_weight:
        profile = profile.model_copy(
            update={
                "goal_months": None,
                **({"pace": None} if previous and previous.goal_months else {}),
            }
        )
    estimate = None
    if profile.goal_months and profile.mode(today) != "tracker":
        unchanged = (
            previous
            and previous.pace is not None
            and (profile.goal, profile.goal_weight, profile.goal_months, profile.weight)
            == (previous.goal, previous.goal_weight, previous.goal_months, previous.weight)
        )
        if unchanged:
            profile = profile.model_copy(update={"pace": previous.pace})
        else:
            estimate = goal_estimate(
                app, profile, app.now.astimezone(ZoneInfo(profile.zone)).date()
            )
            profile = profile.model_copy(update={"pace": estimate["pace"] if estimate else None})
    validate_profile(profile, today)
    if profile.mode(today) != "tracker" and not all(
        (profile.sex, profile.height, profile.weight, profile.classified_activity(today))
    ):
        raise RuleError("Заполните сведения о себе и активности.")
    if profile.everyday_routine and (activity := profile.classified_activity(today)):
        profile = profile.model_copy(
            update={
                "activity": activity,
                "activity_source": "inferred",
                "activity_version": ACTIVITY_VERSION,
            }
        )
    if app.profile_review_required:
        # A direct API preview must not reuse a suspended target or observation
        # merely because the client has not called bootstrap yet.
        app.deactivate_personal()
    old_pins = app.target_preferences() if previous else {}
    pins = {} if remove_pins else old_pins
    result = {
        "profile": profile.model_dump(
            mode="json", exclude={"risk", "circumstance_answer", "personalization"}
        ),
        "age": profile.age(today),
        "pins": pins,
        "removed_pins": old_pins if remove_pins else {},
        "target": None,
        "goal_estimate": estimate,
    }
    effective = app.effective_profile(profile)
    reference = eer(effective, today)
    result["initial_reference"] = reference[0] if reference else None
    result["observed"] = app.learned_maintenance(profile)
    if not previous and profile.weight and app.weight_recording:
        today_label = diary_label(app.now, profile.boundary_minute, profile.zone)
        saved = app.account.questionnaire or {}
        entered_at = saved.get("weight_entered_at")
        # A completed questionnaire can survive a day boundary. Never relabel
        # its previously entered weight as a new observation without review.
        original_label = diary_label(
            datetime.fromisoformat(entered_at) if entered_at else app.now,
            profile.boundary_minute,
            profile.zone,
        )
        start = boundary(today_label, profile.boundary_minute, profile.zone)
        existing = app.db.scalar(
            select(Entry)
            .join(Day, Day.id == Entry.day)
            .where(Entry.owner == app.owner, Entry.kind == "weight", Day.start == start)
        )
        result["initial_weight"] = {
            "date": today_label.isoformat(),
            "entered_date": original_label.isoformat(),
            "existing": {"value": existing.data["value"], "version": existing.version}
            if existing
            else None,
        }
    if (
        previous
        and not remove_pins
        and not app.age_review_pending
        and app.same_estimation_inputs(previous, profile)
        and (
            previous.goal,
            previous.goal_weight,
            previous.pace,
            previous.weight,
            previous.risk,
            previous.personalization,
        )
        == (
            profile.goal,
            profile.goal_weight,
            profile.pace,
            profile.weight,
            profile.risk,
            profile.personalization,
        )
        and (current := app.target())
    ):
        return {**result, "target": app.target_values(current), "unchanged": True}
    try:
        same_goal = previous and (previous.goal, previous.goal_weight) == (
            profile.goal,
            profile.goal_weight,
        )
        target, details = plan_target(
            effective,
            today,
            maintenance=app.learned_maintenance(profile),
            pins=pins,
            synthetic=app.settings.synthetic,
            allow_reached=bool(same_goal),
        )
        return {**result, "target": target.model_dump(), "details": details}
    except RuleError as error:
        return {
            **result,
            "reason": str(error),
            **({"reason_code": "tracker"} if str(error) == TRACKER_COPY else {}),
        }


def survey_state(app):
    return weekly_survey.state(app)


def height_check(app):
    profile = app.profile
    if (
        not profile
        or app.profile_review_required
        or profile.age(app.today) not in range(14, 19)
        or not profile.height
    ):
        return None
    last = app.record("mini_height", "review")
    reviewed = datetime.fromisoformat(last.data["at"]) if last else app.account.created
    date = reviewed.astimezone(ZoneInfo(app.config_at(app.now).zone)).date()
    month = date.month - 1 + 6
    year, month = date.year + month // 12, month % 12 + 1
    due = date.replace(year=year, month=month, day=min(date.day, monthrange(year, month)[1]))
    return {"height": profile.height} if app.today >= due else None


def mark_height_review(app):
    row = app.record("mini_height", "review", {"at": app.now.isoformat()})
    row.data = {"at": app.now.isoformat()}


def quota_status(app):
    hours = app.settings.food_quota_hours
    window = timedelta(hours=hours)
    limit = effective_limit(app.db, app.settings, "food_quota")
    used = sorted(
        row.created
        for row in app.db.scalars(app.records("quota").where(Record.created > app.now - window))
        if row.data["state"] != "released"
    )
    return {
        "limit": limit,
        "remaining": max(0, limit - len(used)),
        "hours": hours,
        "next": (used[max(0, len(used) - limit)] + window).isoformat() if used and limit else None,
    }


def bootstrap(app, *, offer_prompt=True):
    from nutrium.admin_panel import available

    access = app.access()
    if access == "blocked":
        # A former tester may manage their data, but must not receive diary,
        # profile, survey, quota or administrative state on ordinary startup.
        design = app.account.settings.get("appearance")
        return {
            "access": "blocked",
            "pilot": app.settings.pilot,
            "design": design if design in DESIGNS else DESIGNS[0],
            "profile": None,
            "profile_review_required": False,
            "profile_version": app.account.profile_version,
            "scope_version": SCOPE_VERSION,
            "personal_available": False,
            "can_weigh": False,
            "weight_recording": False,
            "settings": {},
            "meal_plan": meal_plan({}),
            "questionnaire": None,
            "legal_version": app.settings.published_legal_version,
            "legal_links": app.settings.legal_links if app.settings.published_legal_version else {},
            "recognition": False,
            "voice": False,
            "survey": None,
            "admin": False,
            "age_review": None,
            "height_check": None,
            "quota": {"limit": 0, "remaining": 0, "hours": 0, "next": None},
        }

    design = app.account.settings.get("appearance")
    if design not in DESIGNS:
        design = choice(DESIGNS)
        app.account.settings = {**app.account.settings, "appearance": design}
    profile = app.profile
    review_required = app.profile_review_required
    if review_required:
        # Also reconcile old profiles whose restriction predates this build.
        app.deactivate_personal()
    result = {
        "access": access,
        "pilot": app.settings.pilot,
        "profile": app.account.profile or None,
        "profile_review_required": review_required,
        "scope_version": SCOPE_VERSION,
        "personal_available": app.mode != "tracker",
        "can_weigh": app.can_weigh,
        "weight_recording": app.weight_recording,
        "settings": app.account.settings,
        "meal_plan": meal_plan(app.account.settings),
        "meal_plan_defaults": meal_plan({}),
        "show_meal_update": bool(profile and not app.account.settings.get("meal_update_seen")),
        "show_update": bool(
            profile
            and access in ("paid", "trial")
            and not review_required
            and (
                app.account.settings.get("update_notice_seen") != UPDATE_NOTICE
                or app.account.settings.get("scope_version") != SCOPE_VERSION
            )
        ),
        "questionnaire": app.account.questionnaire,
        "legal_version": app.settings.published_legal_version,
        "legal_links": app.settings.legal_links if app.settings.published_legal_version else {},
        "recognition": app.settings.recognition_available,
        "voice": app.settings.voice_available,
        "survey": survey_state(app),
        "survey_due": due.isoformat() if (due := weekly_survey.due_at(app)) else None,
        "admin": available(app),
        "design": design,
        "age_review": app.age_band
        if profile and profile.mode(app.today) != "tracker" and app.age_review_pending
        else None,
        "height_check": height_check(app),
        "quota": quota_status(app),
        "profile_version": app.account.profile_version,
    }
    if profile and app.age_review_pending:
        app.clear_active_target()
    if access in ("onboarding", "paid", "trial"):
        result["drafts"] = [
            draft_view(row, app)
            for row in app.open_drafts()
            if row.kind == "mini_profile"
            and row.data.get("mini")
            and row.data.get("policy") == PROFILE_PREVIEW_POLICY
        ]
    if profile and not review_required and access in ("paid", "trial"):
        result["diary"] = diary(app)
        result["has_food"] = (
            app.db.scalar(
                select(Entry.id).where(Entry.owner == app.owner, Entry.kind == "food").limit(1)
            )
            is not None
        )
        if prompt := app.yesterday_completeness(repeat_pending=True, offer_new=offer_prompt):
            result["completeness"] = day_info(prompt)
        due = next_report(app)
        result["next_report"] = due.isoformat() if due else None
        result["clock"] = {
            "zone": app.config_at(app.now).zone,
            "minute": app.config_at(app.now).minute,
            "next_boundary": app.end_of(app.day_at(app.now)).isoformat(),
        }
    return result


def open_draft(app, data):
    row = app.owned(Draft, data["id"])
    if row.state != "open" or row.version != data["version"] or row.updated + DRAFT_TTL <= app.now:
        raise RuleError("Черновик устарел. Откройте его снова.")
    if app.profile_review_required and (row.kind == "target" or app.measurement_draft(row)):
        raise RuleError(TRACKER_COPY)
    if row.kind == "mini_profile" and row.data.get("policy") != PROFILE_PREVIEW_POLICY:
        raise RuleError("Расчёт устарел. Проверьте данные профиля снова.")
    return row


def media_image(encoded, *, max_edge=1800):
    if not isinstance(encoded, str) or len(encoded) > 17 * 1024 * 1024:
        raise RuleError("Фотография слишком большая.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise RuleError("Не удалось прочитать фотографию.") from error
    image, barcodes = image_data(raw, max_edge=max_edge)
    if image is None:
        raise RuleError("Не удалось прочитать фотографию. Проверьте формат и размер.")
    return {"image": base64.b64encode(image).decode(), "barcodes": barcodes}


def survey_answers(raw, *, complete=False):
    return weekly_survey.validate_answers(raw, complete=complete)


def editable_food(raw):
    """Bounded form state; null means missing, never a nutrition value."""
    if not isinstance(raw, dict):
        raise RuleError("Проверьте блюдо.")
    name = raw.get("name", "")
    if not isinstance(name, str) or len(name) > 120:
        raise RuleError("Проверьте название.")
    result = {"name": name, "unit": raw.get("unit", "g"), "basis_unit": raw.get("basis_unit", "g")}
    if result["unit"] not in ("g", "ml", "serving") or result["basis_unit"] not in (
        "g",
        "ml",
        "serving",
    ):
        raise RuleError("Выберите единицу измерения.")

    def number(value):
        if value is None:
            return None
        if type(value) not in (float, int) or not -1_000_000 <= value <= 1_000_000:
            raise RuleError("Проверьте количество и пищевую ценность.")
        return value

    for key in ("amount", "basis_amount", "serving_mass", "density", "item_count"):
        result[key] = number(raw.get(key, 100 if key == "basis_amount" else None))
    basis = raw.get("basis", {})
    if not isinstance(basis, dict):
        raise RuleError("Проверьте пищевую ценность.")
    result["basis"] = {key: number(basis.get(key)) for key in METRICS}
    return result


def stage_manual(app, raw, day, *, workflow, origin, template=False):
    candidate = editable_food(raw)
    try:
        item = flat(candidate)
    except (ValueError, TypeError):
        item = None
    return app.draft(
        "food",
        mini=True,
        template=template,
        day=day,
        origin_day=origin,
        workflow=workflow,
        items=[item] if item else [],
        manual_input=None if item else candidate,
        candidate_hint=candidate["name"] or "Новое блюдо",
    )


def food_batch(app):
    """The durable selection contains references, not a second copy of food data."""
    row = app.record("mini_batch", "active")
    if row and (
        row.created + DRAFT_TTL <= app.now or row.data["generation"] != app.account.generation
    ):
        app.db.delete(row)
        return None
    return row


def validate_food_group(app, row, day):
    if (
        row.kind != "food"
        or not row.data.get("mini")
        or row.data.get("processing")
        or row.data.get("ambiguous")
        or row.data.get("pending")
        or row.data.get("question")
        or row.data.get("manual_input")
        or not day
        or row.data.get("day") != day
        or not row.data.get("items")
    ):
        raise RuleError("Группы изменились или требуют уточнения.")
    return [flat(item) for item in row.data["items"]]


def combine_food_groups(app, data):
    refs = data.get("groups", [])
    if not isinstance(refs, list) or not 2 <= len(refs) <= 25:
        raise RuleError("Выберите блюда для объединения.")
    rows = [open_draft(app, ref) for ref in refs]
    if len({r.id for r in rows}) != len(rows):
        raise RuleError("Блюдо выбрано дважды.")
    day = rows[0].data.get("day")
    workflow = rows[0].data.get("workflow")
    if any(r.data.get("workflow") != workflow for r in rows):
        raise RuleError("Объедините блюда одной записи.")
    foods = [
        Food.from_snapshot(item) for row in rows for item in validate_food_group(app, row, day)
    ]
    from nutrium.domain import Nutrition

    def mass(f):
        if f.unit == "g":
            return f.amount
        if f.unit == "ml" and f.density:
            return f.amount * f.density
        if f.unit == "serving" and f.serving_mass:
            return f.amount * f.serving_mass
        return None

    masses = [mass(f) for f in foods]
    grams = sum(masses) if all(m is not None for m in masses) else None
    # One combined serving is precisely the sum of the explicitly selected
    # consumed portions, not a guessed mass.
    unit, amount = ("g", grams) if grams else ("serving", 1)
    combined = Food(
        name=" + ".join(f.name for f in foods)[:120],
        amount=amount,
        unit=unit,
        basis_amount=amount,
        basis_unit=unit,
        basis=Nutrition.total([f.actual() for f in foods]),
    )
    first = rows[0]
    reservation = next((r.data.get("reservation") for r in rows if r.data.get("reservation")), None)
    app.edit_draft(
        first,
        items=[flat(combined.snapshot())],
        label_source=None,
        model_answer=None,
        candidate_hint=combined.name,
        reservation=reservation,
    )
    for row in rows[1:]:
        app.cancel(row)
    return draft_view(first, app)


def dispatch(app, action, data):
    if action == "goal_estimate":
        profile = ProfileData.model_validate(data["profile"])
        try:
            today = app.now.astimezone(ZoneInfo(profile.zone)).date()
        except (ValueError, KeyError) as error:
            raise RuleError("Укажите часовой пояс.") from error
        if (
            profile.risk
            or profile.circumstance_answer == "yes"
            or not profile.personalization
            or (
                (profile.birth or profile.age_years is not None)
                and profile.mode(today) == "tracker"
            )
        ):
            return None
        return goal_estimate(app, profile, today)
    if action == "bootstrap":
        return bootstrap(app, offer_prompt=data.get("offer_prompt", True) is True)
    if action == "appearance":
        design = data.get("design")
        if design not in DESIGNS or app.access() not in ("paid", "trial"):
            raise RuleError("Оформление недоступно.")
        app.account.settings = {**app.account.settings, "appearance": design}
        return {"design": design}
    if action == "weight_prompt_claim":
        # Claim under the existing account lock, independently of measurement writes.
        if not app.profile or app.access() not in ("paid", "trial") or not app.can_weigh:
            return False
        day = app.day_at(app.now)
        if (
            data.get("day") != day.id
            or app.account.settings.get("weight_prompt_day") == day.id
            or any(entry.kind == "weight" for entry in app.entries(day))
        ):
            return False
        app.account.settings = {**app.account.settings, "weight_prompt_day": day.id}
        return True
    if action == "receipt_resolve":
        # A reload keeps only the opaque operation ID. Under the same account
        # lock, either find its receipt or close the ID against a delayed request.
        try:
            key = f"{app.account.generation}:{UUID(data['id']).hex}"
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise RuleError("Некорректный идентификатор операции.") from error
        receipt = app.record("mini_receipt", key)
        if receipt is None:
            app.record("mini_receipt", key, {"action": "aborted"})
            return {"committed": False}
        return {"committed": receipt.data["action"] != "aborted"}

    if action == "feedback":
        message = data.get("text", "")
        if not isinstance(message, str):
            raise RuleError("Введите текст отзыва.")
        message = message.strip()
        images = data.get("images", [data["image"]] if data.get("image") else [])
        if not isinstance(images, list) or len(images) > 5:
            raise RuleError("Прикрепите не больше пяти снимков экрана.")
        if len(message) > 4000 or not (message or images):
            raise RuleError("Добавьте сообщение или снимок экрана (до 4000 символов).")
        # Missing and explicit null both mean no diagnostic attachment.
        context = sanitize_diagnostics(data.get("diagnostics"))
        screen = context.get("screen") if context else None
        design = context.get("design") if context else None
        screenshots = [media_image(image)["image"] for image in images]
        app.record(
            "feedback",
            uid(),
            {
                "text": message,
                "miniapp_images": screenshots,
                "context": context,
                "screen": screen,
                "design": design,
                "audience": "beta" if app.settings.pilot else "ordinary",
            },
        )
        return {"ok": True}
    if action in ("event", "active_time"):
        # Acknowledge obsolete client telemetry without collecting anything.
        return {"ok": True}
    if action == "export":
        return app.export_data()
    if action == "delete_account":
        if data.get("confirm") is not True:
            raise RuleError("Подтвердите удаление аккаунта.")
        app.delete_account()
        return {"ok": True}
    if app.access() not in ("onboarding", "paid", "trial"):
        raise RuleError("Доступ истёк.")
    if action == "meal_update_seen":
        app.require_diary()
        app.account.settings = {**app.account.settings, "meal_update_seen": True}
        return {"ok": True}
    if action == "update_seen":
        app.require_diary()
        app.account.settings = {
            **app.account.settings,
            "update_notice_seen": UPDATE_NOTICE,
            "meal_update_seen": True,
            "scope_version": SCOPE_VERSION,
        }
        return {"ok": True}
    if action == "profile_birth_correct":
        if (
            not app.profile
            or data.get("base") != app.account.profile_version
            or data.get("confirm") is not True
        ):
            raise RuleError("Подтвердите изменение даты рождения.")
        profile = ProfileData.model_validate(
            {**app.account.profile, "birth": data["birth"], "age_years": None, "age_as_of": None}
        )
        age = profile.age(app.today)
        if age is None or not 0 <= age < 14:
            raise RuleError("Проверьте дату рождения.")
        app.account.profile = {
            **app.account.profile,
            "birth": profile.birth.isoformat(),
            "age_years": None,
            "age_as_of": None,
        }
        app.account.settings = {**app.account.settings, "mini_age_band": "under14"}
        app.account.profile_version += 1
        app.account.questionnaire = None
        app.deactivate_personal()
        return {"ok": True}
    if action == "questionnaire":
        if app.profile and (
            (not app.age_review_pending and not app.profile_review_required)
            or data.get("base") != app.account.profile_version
        ):
            raise RuleError("Используйте редактирование профиля.")
        raw = data.get("profile", {})
        # Validate field types without requiring a complete questionnaire.
        candidate = ProfileData.model_validate(raw)
        if (
            candidate.risk
            or candidate.circumstance_answer == "yes"
            or not candidate.personalization
        ):
            raise RuleError("Обновите приложение и проверьте профиль снова.")
        raw = {
            key: value
            for key, value in raw.items()
            if key not in ("risk", "circumstance_answer", "personalization")
        }
        previous = app.account.questionnaire or {}
        weight_entered_at = previous.get("weight_entered_at")
        if raw.get("weight") is not None and (
            previous.get("profile", {}).get("weight") != raw["weight"] or not weight_entered_at
        ):
            weight_entered_at = app.now.isoformat()
        app.account.questionnaire = {
            "profile": raw,
            "step": max(0, min(16, int(data.get("step", 0)))),
            "preferences": data.get("preferences", previous.get("preferences", {})),
            "weight_entered_at": weight_entered_at,
            "review": bool(app.profile),
            "scope_version": SCOPE_VERSION,
            "base": app.account.profile_version,
        }
        return {"ok": True}
    if action == "profile_preview":
        if app.profile and data.get("base") != app.account.profile_version:
            raise RuleError("Профиль изменился. Откройте его снова.")
        preview = profile_preview(
            app,
            data["profile"],
            remove_pins=data.get("remove_pins") is True,
        )
        for old in app.open_drafts():
            if old.kind == "mini_profile":
                app.cancel(old)
        row = app.draft(
            "mini_profile",
            mini=True,
            policy=PROFILE_PREVIEW_POLICY,
            preview=preview,
            base=app.account.profile_version,
            base_target=app.account.active_target,
            base_pins=app.target_preferences(),
        )
        return draft_view(row, app)
    if action == "profile_confirm":
        row = open_draft(app, data)
        if (
            row.kind != "mini_profile"
            or row.data["base"] != app.account.profile_version
            or row.data.get("base_target") != app.account.active_target
            or row.data.get("base_pins", {}) != app.target_preferences()
        ):
            raise RuleError("Профиль изменился. Повторите расчёт.")
        scope_acknowledged = (
            type(data.get("scope_version")) is int and data["scope_version"] == SCOPE_VERSION
        )
        review_required = app.profile_review_required
        if (not app.profile or review_required) and not scope_acknowledged:
            raise RuleError("Ознакомьтесь с ограничениями применения Nutrium.")
        version = app.settings.published_legal_version
        if version and data.get("legal_version") != version:
            raise RuleError("Ознакомьтесь с актуальными документами.")
        if version and not app.record("legal_acceptance", version):
            app.record(
                "legal_acceptance",
                version,
                {
                    "version": version,
                    "accepted_at": app.now.isoformat(),
                    "links": app.settings.legal_links,
                },
            )
        preview = row.data["preview"]
        profile = ProfileData.model_validate(preview["profile"])
        today = app.today if app.profile else app.now.astimezone(ZoneInfo(profile.zone)).date()
        if preview.get("age") != profile.age(today):
            raise RuleError("Возраст изменился. Повторите расчёт.")
        target = (
            Target.model_validate(preview["target"])
            if preview["target"] and data.get("use_target") is True and not preview.get("unchanged")
            else None
        )
        initial = not app.profile
        if (
            (initial or review_required)
            and preview["target"]
            and data.get("use_target") is not True
        ):
            raise RuleError("Подтвердите цели питания.")
        if preview.get("removed_pins") and (
            target is None or data.get("confirm_remove_pins") is not True
        ):
            raise RuleError("Подтвердите сброс ручных значений.")
        record_weight = initial
        expected_weight = 0
        if record_weight and (weight := preview.get("initial_weight")):
            current_label = diary_label(app.now, profile.boundary_minute, profile.zone).isoformat()
            if current_label != weight["date"]:
                raise RuleError("День изменился. Проверьте вес и подтвердите настройку снова.")
            if weight["entered_date"] != weight["date"] and data.get("weight_current") is not True:
                raise RuleError("Уточните, актуален ли введённый вес.")
            if weight["existing"]:
                if data.get("replace_weight") is not True:
                    raise RuleError("Подтвердите замену измерения.")
                expected_weight = weight["existing"]["version"]
        previous_height = app.profile.height if app.profile else None
        app.confirm_profile(
            profile,
            target,
            pins=preview.get("pins", {}),
            record_initial_weight=record_weight,
            record_changed_weight=False,
            initial_weight_version=expected_weight,
            preserve_target=not initial and data.get("use_target") is not True,
        )
        if initial:
            options = data.get("preferences", {})
            if (
                not isinstance(options, dict)
                or type(options.get("meal_enabled", False)) is not bool
            ):
                raise RuleError("Проверьте настройки дневника.")
            plan = meal_plan(app.account.settings)
            app.account.settings = {
                **app.account.settings,
                "meal_plan": {**plan, "enabled": options.get("meal_enabled", False)},
                "meal_update_seen": True,
                "update_notice_seen": UPDATE_NOTICE,
            }
            if app.can_weigh and "weight" not in app.account.settings:
                weight = options.get("weight", {"enabled": True, "hour": 8, "minute": 0})
                if (
                    not isinstance(weight, dict)
                    or type(weight.get("enabled")) is not bool
                    or type(weight.get("hour")) is not int
                    or type(weight.get("minute")) is not int
                    or not 0 <= weight["hour"] < 24
                    or not 0 <= weight["minute"] < 60
                ):
                    raise RuleError("Проверьте время напоминания.")
                app.apply_settings(
                    {"schedule": ("weight", weight), "weight_gap": weight["enabled"]}
                )
        app.account.settings = {
            **app.account.settings,
            "mini_age_band": app.age_band,
            **({"scope_version": SCOPE_VERSION} if scope_acknowledged else {}),
        }
        if profile.height and (initial or profile.height != previous_height):
            mark_height_review(app)
        if initial and app.settings.pilot and app.settings.beta_tools:
            app.record("mini_test", "enrolled", {})
        row.state, row.data = "confirmed", {"result": {"ok": True}}
        return {"ok": True}
    app.require_diary()
    if action == "voice_start":
        from nutrium.mini_recognition import normalize_audio

        if not app.settings.voice_available:
            raise RuleError("Голосовой ввод недоступен.")
        if not quota_status(app)["remaining"] and not any(
            d.data.get("reservation") for d in app.open_drafts() if d.kind in ("food", "edit")
        ):
            raise RuleError("Лимит распознаваний исчерпан.")
        if app.db.scalar(
            select(Job.id).where(
                Job.owner == app.owner,
                Job.kind == "mini_voice",
                Job.status.in_(("ready", "running")),
            )
        ):
            raise RuleError("Дождитесь окончания распознавания голоса.")
        job = app.job("mini_voice", uid(), {"audio": normalize_audio(data["audio"])})
        return {"id": job.id}
    if action in ("voice_status", "voice_cancel"):
        job = app.owned(Job, data["id"])
        if job.kind != "mini_voice" or job.generation != app.account.generation:
            raise RuleError("Запись недоступна.")
        if action == "voice_cancel":
            job.status, job.data = "canceled", {}
            return {"ok": True}
        if job.status in ("ready", "running"):
            return {"status": "processing"}
        if job.status == "done" and job.data.get("text"):
            return {"status": "done", "text": job.data["text"]}
        return {"status": "failed", "error": job.data.get("error", "Не удалось распознать голос.")}
    if action == "abandon_food":
        # Discard transient Mini App work without committing any remaining batch.
        rows = [r for r in app.open_drafts() if r.kind in ("food", "edit") and r.data.get("mini")]
        if "groups" in data:
            refs = data["groups"]
            current = [
                {"id": row.id, "version": row.version}
                for row in rows
                if row.kind == "food" and not row.data.get("template")
            ]
            if (
                not isinstance(refs, list)
                or len(refs) != len(current)
                or any(ref not in refs for ref in current)
            ):
                raise RuleError("Черновик устарел. Откройте его снова.")
        if batch := food_batch(app):
            app.db.delete(batch)
        for row in rows:
            app.cancel(row)
        # A late transcription cannot restore abandoned input or block a new one.
        for job in app.db.scalars(
            select(Job).where(
                Job.owner == app.owner,
                Job.kind == "mini_voice",
                Job.generation == app.account.generation,
                Job.status != "canceled",
            )
        ):
            job.status, job.data = "canceled", {}
        return {"ok": True}
    if action in ("entry_update", "entry_delete_now"):
        row = app.owned(Entry, data["id"])
        if row.kind != "food" or row.version != data["version"]:
            raise RuleError("Запись изменилась. Откройте её снова.")
        if action == "entry_delete_now":
            draft = app.draft("delete_entry", entry=row.id, base=row.version, day=row.day)
        else:
            draft = app.draft(
                "edit",
                entry=row.id,
                base=row.version,
                day=row.day,
                items=[flat(data["food"])],
                **(
                    {
                        "meal_period": meal_assignment(
                            app, data["meal_id"], started=row.confirmed.isoformat()
                        )
                    }
                    if data.get("meal_id") is not None
                    and meal_plan(app.account.settings)["enabled"]
                    else {}
                ),
            )
        return app.confirm(draft.id, draft.version)
    if action == "food_review_save":
        refs = data.get("groups", [])
        if not isinstance(refs, list) or not 1 <= len(refs) <= 25:
            raise RuleError("Выберите блюда.")
        rows = [open_draft(app, ref) for ref in refs]
        if len({row.id for row in rows}) != len(rows):
            raise RuleError("Проверьте блюда.")
        for row in rows:
            validate_food_group(app, row, row.data.get("day"))
        if sum(len(row.data["items"]) for row in rows) > 25:
            raise RuleError("Не более 25 блюд за одну запись.")
        days = {row.data["day"] for row in rows}
        destination = next(iter(days)) if len(days) == 1 else select_day(app, data.get("origin")).id
        ids = []
        for row in rows:
            assignment = meal_assignment(
                app, data.get("meal_id"), started=row.data.get("meal_started")
            )
            if assignment:
                app.edit_draft(row, meal_period=assignment)
            ids.extend(app.confirm(row.id, row.version)["ids"])
        return {"day": destination, "ids": ids}
    if action == "diary":
        return diary(app, data.get("day"))
    if action == "drafts":
        # While recognition is running, avoid reading the photos in Draft.data.
        # Completion and failure both advance the processing draft's version.
        if (waiting := data.get("waiting_for")) is not None:
            if (
                not isinstance(waiting, dict)
                or not isinstance(waiting.get("id"), str)
                or type(waiting.get("version")) is not int
            ):
                raise RuleError("Проверьте данные черновика.")
            version = app.db.scalar(
                select(Draft.version).where(
                    Draft.id == waiting["id"],
                    Draft.owner == app.owner,
                    Draft.kind.in_(("food", "edit")),
                    Draft.state == "open",
                    Draft.updated > app.now - DRAFT_TTL,
                )
            )
            if version == waiting["version"]:
                return None
        return [
            draft_view(row, app)
            for row in app.open_drafts()
            if row.data.get("mini")
            and (row.kind != "mini_profile" or row.data.get("policy") == PROFILE_PREVIEW_POLICY)
        ]
    if action == "height_review":
        if not height_check(app) or data.get("answer") not in ("unchanged", "skip"):
            raise RuleError("Проверка роста недоступна.")
        mark_height_review(app)
        return {"ok": True}
    if action == "manual_prepare":
        raw = data.get("items", [])
        if not isinstance(raw, list) or not 1 <= len(raw) <= 25:
            raise RuleError("Добавьте от одной до 25 позиций.")
        if any(d.kind in ("food", "edit") and d.data.get("mini") for d in app.open_drafts()):
            raise RuleError("Отмените текущую запись еды и попробуйте снова.")
        day = select_day(app, data.get("day")).id
        origin = select_day(app, data.get("origin") or day).id
        workflow = uid()
        return [
            draft_view(
                stage_manual(
                    app,
                    item,
                    day,
                    workflow=workflow,
                    origin=origin,
                    template=data.get("template") is True,
                ),
                app,
            )
            for item in raw
        ]
    if action == "draft_add":
        row = open_draft(app, data)
        if row.kind != "food" or row.data.get("processing") or not row.data.get("day"):
            raise RuleError("Сначала выберите день и завершите обработку.")
        if len([r for r in app.open_drafts() if r.kind == "food" and r.data.get("mini")]) >= 25:
            raise RuleError("Разделите запись на несколько частей.")
        workflow = row.data.get("workflow") or uid()
        if not row.data.get("workflow"):
            app.edit_draft(row, workflow=workflow)
        return draft_view(
            stage_manual(
                app,
                {},
                row.data["day"],
                workflow=workflow,
                origin=row.data.get("origin_day") or row.data["day"],
                template=bool(row.data.get("template")),
            ),
            app,
        )
    if action == "draft_split":
        row = open_draft(app, data)
        if (
            row.kind != "food"
            or row.data.get("processing")
            or row.data.get("pending")
            or row.data.get("question")
            or len(row.data.get("items", [])) < 2
        ):
            raise RuleError("Нет готовых блюд для разделения.")
        items = row.data["items"]
        workflow = row.data.get("workflow") or row.data.get("reservation") or uid()
        common = {**row.data, "workflow": workflow, "media": [], "audio": None, "input_text": None}
        app.edit_draft(row, items=[items[0]], workflow=workflow, candidate_hint=items[0]["name"])
        for item in items[1:]:
            app.draft("food", **{**common, "items": [item], "candidate_hint": item["name"]})
        return draft_view(row, app)
    if action == "draft_save_input":
        row = open_draft(app, data)
        if row.kind != "food" or row.data.get("processing"):
            raise RuleError("Дождитесь окончания обработки.")
        candidate = editable_food(data["item"])
        updates = {
            "manual_input": candidate,
            "candidate_hint": candidate["name"] or row.data.get("candidate_hint"),
        }
        if data.get("day"):
            updates.update(day=select_day(app, data["day"]).id, ambiguous=[])
        app.edit_draft(row, **updates)
        return draft_view(row, app)
    if action == "draft_cancel_groups":
        groups = data.get("groups", [])
        if not isinstance(groups, list) or not 1 <= len(groups) <= 25:
            raise RuleError("Выберите запись.")
        rows = [open_draft(app, group) for group in groups]
        if (
            len({row.id for row in rows}) != len(rows)
            or len({row.kind for row in rows}) != 1
            or any(row.kind not in ("food", "edit") or not row.data.get("mini") for row in rows)
        ):
            raise RuleError("Проверьте группы записи.")
        for row in rows:
            app.cancel(row)
        return {"ok": True}
    if action == "draft_combine":
        return combine_food_groups(app, data)
    if action == "new_food":
        if not 1 <= len(data["items"]) <= 25:
            raise RuleError("Добавьте от одной до 25 позиций.")
        row = app.new_food(
            [Food.from_snapshot(flat(item)) for item in data["items"]],
            day=select_day(app, data.get("day")).id,
        )
        app.edit_draft(row, mini=True, origin_day=row.data["day"])
        return draft_view(row, app)
    if action == "confirm_food":
        items = [flat(item) for item in data["items"]]
        if not items or len(items) > 25:
            raise RuleError("Добавьте от одной до 25 позиций.")
        if data.get("id"):
            row = open_draft(app, data)
            if row.kind not in ("food", "edit") or row.data.get("processing"):
                raise RuleError("Дождитесь окончания обработки.")
            if row.kind == "edit" and len(items) != 1:
                raise RuleError("Для замены укажите одну позицию.")
            updates = {"items": items, "question": None, "pending": None, "manual_input": None}
            if (row.kind == "food" or data.get("meal_id") is not None) and (
                assignment := meal_assignment(
                    app, data.get("meal_id"), started=row.data.get("meal_started")
                )
            ):
                updates["meal_period"] = assignment
            if data.get("day"):
                updates.update(day=select_day(app, data["day"]).id, ambiguous=[])
            app.edit_draft(row, **updates)
        else:
            row = app.new_food(
                [Food.from_snapshot(item) for item in items],
                day=select_day(app, data.get("day")).id,
            )
        if (
            row.kind == "food"
            and "meal_period" not in row.data
            and (
                assignment := meal_assignment(
                    app, data.get("meal_id"), started=row.data.get("meal_started")
                )
            )
        ):
            app.edit_draft(row, meal_period=assignment)
        return app.confirm(row.id, row.version)
    if action == "confirm_food_groups":
        groups = data.get("groups", [])
        if not isinstance(groups, list) or not 1 <= len(groups) <= 25:
            raise RuleError("Выберите группы записи.")
        day = select_day(app, data["day"])
        seen = set()
        prepared = []
        for group in groups:
            row = open_draft(app, group)
            if (
                row.id in seen
                or row.kind != "food"
                or not row.data.get("mini")
                or row.data.get("processing")
                or row.data.get("ambiguous")
                or row.data.get("pending")
                or row.data.get("question")
                or row.data.get("manual_input")
                or row.data.get("day") != day.id
            ):
                raise RuleError("Группы изменились или относятся к разным дням.")
            seen.add(row.id)
            items = [flat(item) for item in group["items"]]
            if not items or len(items) > 25:
                raise RuleError("Заполните выбранные блюда.")
            prepared.append((row, items))
        if sum(len(items) for _, items in prepared) > 25:
            raise RuleError("Выберите не более 25 блюд.")
        ids = []
        for row, items in prepared:
            app.edit_draft(row, items=items, pending=None, question=None)
            ids.extend(app.confirm(row.id, row.version)["ids"])
        return {"day": day.id, "ids": ids}
    if action == "recognize":
        from nutrium.mini_recognition import enqueue

        return draft_view(enqueue(app, data), app)
    if action == "draft_date":
        row = open_draft(app, data)
        if row.kind not in ("food", "edit") or row.data.get("processing"):
            raise RuleError("Дождитесь окончания обработки.")
        app.edit_draft(row, day=select_day(app, data["day"]).id, ambiguous=[])
        return draft_view(row, app)
    if action == "draft_update":
        row = open_draft(app, data)
        if row.kind not in ("food", "edit", "meal") or row.data.get("processing"):
            raise RuleError("Дождитесь окончания обработки.")
        items = [flat(item) for item in data["items"]]
        if not items or len(items) > 25 or (row.kind == "edit" and len(items) != 1):
            raise RuleError("Заполните блюда.")
        if (row.data.get("pending") or {}).get("missing_name"):
            from nutrium.recognition import missing_label_name

            if any(missing_label_name(item["name"]) for item in items):
                raise RuleError("Укажите название блюда.")
        updates = {
            "items": items,
            "question": None,
            "pending": None,
            "manual_input": None,
            "candidate_hint": items[0]["name"] if len(items) == 1 else None,
        }
        if row.data.get("portion_estimated"):
            # Rescaling a piece count still relies on the estimated weight per piece.
            old = row.data.get("items") or []
            updates["portion_estimated"] = (
                len(old) == len(items) == 1
                and old[0]["unit"] == items[0]["unit"]
                and math.isclose(
                    old[0]["amount"] / (old[0].get("item_count") or 1),
                    items[0]["amount"] / (items[0].get("item_count") or 1),
                )
            )
        if row.data.get("label_source"):
            updates["label_source"] = edited_label_source(row, items)
        if "day" in data:
            updates.update(day=select_day(app, data["day"]).id, ambiguous=[])
        app.edit_draft(row, **updates)
        return draft_view(row, app)
    if action == "draft_cancel":
        row = open_draft(app, data)
        app.cancel(row)
        return {"ok": True}
    if action == "confirm":
        row = app.owned(Draft, data["id"])
        if row.kind == "mini_profile":
            raise RuleError("Подтвердите профиль отдельно.")
        return app.confirm(row.id, data["version"])
    if action == "weight":
        day = select_day(app, data.get("day"))
        value = float(data["value"])
        if "id" in data:
            measurement = app.owned(Entry, data["id"])
            if measurement.kind != "weight" or measurement.day != day.id:
                raise RuleError("Измерение изменилось. Откройте его снова.")
            app.measure(day, "weight", value, expected=data["version"])
            return {"ok": True}
        row = app.log_weight(value, day=day)
        if isinstance(row, Draft):
            app.edit_draft(row, mini=True)
            return {"draft": draft_view(row, app)}
        return {"ok": True}
    if action == "entry_delete_edit":
        edit = open_draft(app, data)
        if edit.kind != "edit" or edit.data.get("processing"):
            raise RuleError("Откройте редактирование записи.")
        row = app.owned(Entry, edit.data["entry"])
        if row.kind != "food" or row.version != edit.data["base"]:
            raise RuleError("Запись изменилась. Откройте её снова.")
        removal = app.draft("delete_entry", entry=row.id, base=row.version, day=row.day)
        result = app.confirm(removal.id, removal.version)
        app.cancel(edit)
        return result
    if action == "recent_foods":
        return [
            {"id": row.id, "version": row.version, "food": flat(row.data)}
            for row in app.db.scalars(
                select(Entry)
                .where(Entry.owner == app.owner, Entry.kind == "food")
                .order_by(Entry.confirmed.desc(), Entry.id.desc())
                .limit(20)
            )
        ]
    if action == "entry_repeat_now":
        row = app.owned(Entry, data["id"])
        if row.kind != "food" or row.version != data["version"]:
            raise RuleError("Запись изменилась. Откройте её снова.")
        food = repeated_portion(row, data)
        return app.record_food(
            [flat(food.snapshot())],
            day=select_day(app, data.get("day")),
            meal_period=meal_assignment(app, data.get("meal_id")),
        )
    if action in ("entry_edit", "entry_delete", "entry_move", "entry_repeat"):
        row = app.owned(Entry, data["id"])
        if row.kind == "height" or (row.kind == "weight" and not app.can_weigh):
            raise RuleError("Изменение этого измерения сейчас недоступно.")
        if row.version != data["version"]:
            raise RuleError("Запись изменилась. Откройте её снова.")
        if action == "entry_move":
            draft = app.new_move(row.id, select_day(app, data["day"]).id)
        elif action == "entry_delete":
            draft = app.draft("delete_entry", entry=row.id, base=row.version, day=row.day)
        elif action == "entry_repeat" and row.kind == "food":
            draft = app.new_food(
                [Food.from_snapshot(flat(row.data))], day=select_day(app, data.get("day")).id
            )
        elif action == "entry_edit" and row.kind == "food":
            draft = app.draft(
                "edit", entry=row.id, base=row.version, day=row.day, items=[flat(row.data)]
            )
        else:
            raise RuleError("Используйте изменение веса.")
        app.edit_draft(draft, mini=True)
        return draft_view(draft, app)
    if action == "meals":
        return [
            {"id": row.id, "version": row.version, "uses": row.uses, "food": flat(row.data)}
            for row in ranked_meals(app)
        ]
    if action == "meal_save":
        food = flat(data["food"])
        review = data.get("review", [])
        if not isinstance(review, list) or len(review) > 25:
            raise RuleError("Проверьте блюдо.")
        reviewed = [open_draft(app, ref) for ref in review]
        if len({draft.id for draft in reviewed}) != len(reviewed):
            raise RuleError("Проверьте блюда.")
        for draft in reviewed:
            validate_food_group(app, draft, draft.data.get("day"))

        def complete_review():
            for draft in reviewed:
                app.finish_reservation(draft.data.get("reservation"), "charged")
                app.cancel(draft)

        existing = [
            row
            for row in app.db.scalars(select(SavedMeal).where(SavedMeal.owner == app.owner))
            if row.id != data.get("id") and app.same_meal(flat(row.data), food)
        ]
        if data.get("reuse"):
            choice = data["reuse"]
            row = next((row for row in existing if row.id == choice["id"]), None)
            if row is None or row.version != choice["version"]:
                raise RuleError("Блюдо изменилось. Откройте его снова.")
            complete_review()
            return {"ok": True, "id": row.id, "existing": True}
        exact = next(
            (
                row
                for row in existing
                if app.food_identity(Food.from_snapshot(flat(row.data)))
                == app.food_identity(Food.from_snapshot(food))
                and row.data["amount"] == food["amount"]
                and row.data["unit"] == food["unit"]
            ),
            None,
        )
        if exact and not data.get("id"):
            complete_review()
            return {"ok": True, "id": exact.id, "existing": True}
        if existing and not data.get("separate"):
            return {
                "duplicate": {
                    "id": existing[0].id,
                    "version": existing[0].version,
                    "food": flat(existing[0].data),
                }
            }
        if data.get("id"):
            row = app.owned(SavedMeal, data["id"])
            if row.version != data["version"]:
                raise RuleError("Блюдо изменилось. Откройте его снова.")
            row.data, row.version = (
                {**food, "last_used": row.data.get("last_used")},
                row.version + 1,
            )
        else:
            row = SavedMeal(id=uid(), owner=app.owner, data=food)
            app.db.add(row)
        complete_review()
        return {"ok": True, "id": row.id}
    if action == "meal_delete":
        app.apply_meal({"meal_id": data["id"], "base": data["version"], "delete": True})
        return {"ok": True}
    if action == "meal_log":
        row = app.owned(SavedMeal, data["id"])
        if row.version != data["version"]:
            raise RuleError("Блюдо изменилось. Откройте его снова.")
        food = repeated_portion(row, data)
        return app.record_food(
            [flat(food.snapshot())],
            day=select_day(app, data.get("day")),
            meal=row,
            meal_period=meal_assignment(app, data.get("meal_id")),
        )
    if action == "offers":
        return [
            {"id": r.key, "food": flat(r.data["food"])}
            for r in app.db.scalars(app.records("meal_offer").order_by(Record.created))
            if app.meal_offer_open(r)
        ]
    if action == "offer_answer":
        row = app.record("meal_offer", data["id"])
        if not row or not app.meal_offer_open(row):
            raise RuleError("Предложение устарело.")
        if data.get("accept") is True:
            app.apply_meal({"items": [flat(row.data["food"])]})
        row.data = {
            **row.data,
            "status": "accepted" if data.get("accept") is True else "declined",
            "answered": app.now.isoformat(),
        }
        return {"ok": True}
    if action == "day_status":
        app.set_intake_status(data["day"], data.get("status"))
        return {"ok": True}
    if action == "history":
        return [
            {
                key: value
                for key, value in (asdict(point) | {"start": point.start.isoformat()}).items()
                if key != "intraday" or point.intraday is not None
            }
            for point in history_series(
                app,
                period=int(data.get("period", 30)),
                lookback=6,
                minimum=int(data.get("minimum", 0)),
                intraday=data.get("intraday") is True,
            )
        ]
    if action == "energy":
        app.require_personal()
        status = energy_status(app)
        reference = eer(app.effective_profile(), app.today)
        return {
            "initial": reference[0] if app.age_review_pending and reference else status["initial"],
            "estimate": status["estimate"] if not app.age_review_pending else None,
            "target": app.target_values(status["target"]),
            "pins": app.target_preferences(),
            "check": status["check"].data
            if status["check"] and app.weight_recording and not app.age_review_pending
            else None,
            "age_review": app.age_review_pending,
        }
    if action == "target_preview":
        row = app.manual_target_draft(data.get("pins", {}))
        app.edit_draft(row, mini=True)
        return draft_view(row, app)
    if action == "proposal":
        row = app.proposal()
        return draft_view(row, app) if row else None
    if action == "report_status":
        preview = report_preview(app)
        return preview if data.get("include_range") else {"status": preview["status"]}
    if action == "report":
        row = request_report(app, 7)
        return report_view(row)
    if action == "release_report":
        row = release_report(app)
        return report_view(row) if row else None
    if action == "reports":
        app.require_personal()
        return [
            {
                "id": row.id,
                "created": row.created.astimezone(UTC).isoformat(),
                "start": row.data["start"],
                "end": row.data["end"],
                "source": report_source(row),
                "period": row.data.get("period", 7),
            }
            for row in app.db.scalars(app.records("report").order_by(Record.created.desc()))
        ]
    if action == "report_get":
        app.require_personal()
        if data.get("allow_missing") is True and app.db.get(Record, data["id"]) is None:
            return None
        row = app.owned(Record, data["id"])
        if row.kind != "report":
            raise RuleError("Отчёт недоступен.")
        return report_view(row)
    if action == "proposal_get":
        app.require_personal()
        row = app.owned(Draft, data["id"])
        if (
            row.state != "open"
            or row.kind != "target"
            or not row.data.get("proposal")
            or not app.proposal_valid(row.data)
        ):
            raise RuleError("Предложение устарело.")
        return draft_view(row, app)
    if action == "settings":
        allowed = {
            "clock",
            "schedule",
            "schedules",
            "weight_recording",
            "weight_gap",
            "diagnostics",
            "meal_plan",
            "meal_grouped",
        }
        if set(data) - allowed:
            raise RuleError("Настройка недоступна.")
        schedules = data.get("schedules", [])
        if (
            not isinstance(schedules, list)
            or len(schedules) > 2
            or any(not isinstance(item, list) or len(item) != 2 for item in schedules)
            or ("schedule" in data and schedules)
        ):
            raise RuleError("Проверьте настройки уведомлений.")
        if "meal_plan" in data:
            app.account.settings = {
                **app.account.settings,
                "meal_plan": validate_meal_plan(data["meal_plan"]),
            }
        if "meal_grouped" in data:
            if type(data["meal_grouped"]) is not bool or "meal_plan" in data:
                raise RuleError("Проверьте вид дневника.")
            app.account.settings = {
                **app.account.settings,
                "meal_plan": {
                    **meal_plan(app.account.settings),
                    "enabled": data["meal_grouped"],
                },
            }
        app.apply_settings(
            {k: v for k, v in data.items() if k not in ("schedules", "meal_plan", "meal_grouped")}
        )
        seen = set()
        for key, value in schedules:
            if key in seen or not isinstance(value, dict):
                raise RuleError("Проверьте настройки уведомлений.")
            seen.add(key)
            # Do not reset the schedule anchor on an unrelated setting change.
            old = app.account.settings.get(key, {})
            if any(old.get(k) != v for k, v in value.items()):
                app.apply_settings({"schedule": (key, value)})
        return {"ok": True}
    if action == "clear":
        if data.get("confirm") is not True:
            raise RuleError("Подтвердите очистку дневника.")
        app.clear()
        return {"ok": True}
    if action in ("survey_save", "survey_defer", "survey_submit"):
        survey = survey_state(app)
        conflict = "Опрос изменён в другом окне. Откройте его заново."
        if not survey:
            if app.record("mini_survey", "completed"):
                raise RuleError(conflict)
            raise RuleError("Опрос пока недоступен или уже завершён.")
        if action == "survey_defer":
            return {"ok": True}
        revision = data.get("revision")
        if type(revision) is not int or revision != survey["revision"]:
            raise RuleError(conflict)
        answers = survey_answers(data.get("answers", {}), complete=action == "survey_submit")
        revision += 1
        row = app.record("mini_survey", "draft_v2", {"answers": answers, "revision": revision})
        row.data = {"answers": answers, "revision": revision}
        if action == "survey_submit":
            app.record("mini_survey", "completed", answers)
            app.db.delete(row)
        return {"ok": True, "revision": revision}
    raise RuleError("Действие недоступно.")


READ_ACTIONS = frozenset(
    (
        "bootstrap",
        "diary",
        "drafts",
        "meals",
        "recent_foods",
        "offers",
        "history",
        "energy",
        "report_get",
        "report_status",
        "reports",
        "proposal_get",
        "export",
        "admin_feedback",
        "voice_status",
        "goal_estimate",
    )
)


def execute(app, action, data, operation=None):
    """Account lock is held by the adapter. One stable receipt per mutation."""
    if isinstance(action, str) and (action.startswith("admin_") or action == "pilot_open"):
        from nutrium import admin_panel

        # Passwords and administrator data must never enter operation receipts.
        return (
            admin_panel.open_event(app)
            if action == "pilot_open"
            else admin_panel.dispatch(app, action, data)
        )
    if action in READ_ACTIONS:
        return dispatch(app, action, data)
    try:
        key = UUID(operation).hex
    except (ValueError, TypeError, AttributeError) as error:
        raise RuleError("Некорректный идентификатор операции.") from error
    key = f"{app.account.generation}:{key}"
    receipt = app.record("mini_receipt", key)
    fingerprint = hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    if receipt:
        if receipt.data["action"] != action or receipt.data.get("fingerprint") != fingerprint:
            raise RuleError("Идентификатор уже использован.")
        return receipt.data["result"]
    result = dispatch(app, action, data)
    if action not in ("delete_account", "clear", "event", "active_time"):
        app.record(
            "mini_receipt", key, {"action": action, "fingerprint": fingerprint, "result": result}
        )
    return result
