"""Transport-independent input routing and confirmation callbacks."""

import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select

from nutrium.application import DRAFT_TTL, TRACKER_COPY, AmbiguousDay, uid
from nutrium.beta import (
    LIMITS,
    change_limit,
    diagnostic_context,
    feedback_allowed,
    feedback_rows,
    require_admin,
)
from nutrium.domain import ACTIVITIES, METRICS, Food, Nutrition, ProfileData, RuleError
from nutrium.inputs import (
    NUMBER,
    ROUTINE_FIELDS,
    TRAINING_FIELDS,
    UNIT_RE,
    date_value,
    explicit_weight,
    is_question,
    manual_food,
    measure_input,
    metric_input,
    normalize_activity,
    number,
    parse_clock,
    parse_zone,
    quantity,
    questionnaire_input,
    recipe_input,
    self_risk,
    uncertain_self_risk,
    validate_questionnaire,
)
from nutrium.inputs import (
    WEEKDAYS as WEEKDAY_STEMS,
)
from nutrium.onboarding import onboarding_groups, onboarding_step, planned_profile
from nutrium.policy import profile_mode
from nutrium.presentation import TelegramDiary as Diary
from nutrium.presentation import screen_menu
from nutrium.recognition import apply_label, label_identity
from nutrium.storage import Day, Draft, Entry, SavedMeal


def home(app):
    if app.access() in ("expired", "blocked"):
        return {"name": "access"}
    if app.profile:
        return {"name": "today"}
    if (
        app.settings.pilot
        and app.settings.beta_tools
        and not app.profile
        and not app.account.settings.get("pilot_intro")
    ):
        return {"name": "pilot_intro"}
    return {"name": "start"}


SAFE_DIAGNOSTIC_COMMANDS = {"/start", "/menu", "/help", "/admin", "/feedback", "/cancel"}


def command_name(raw):
    words = raw.strip().split(maxsplit=1)
    if words and words[0].startswith("/"):
        return words[0].split("@")[0].lower()
    return None


def show_state(app, state, **kwargs):
    state = {**{key: value for key, value in state.items() if key != "stale"}, **kwargs}
    app.show(state.pop("name"), **state)


def state_back(app, state):
    return state.get("back") or home(app)


def current_screen(app):
    stored = app.presentation.screen
    state = {
        key: value
        for key, value in (stored if isinstance(stored, dict) else {}).items()
        if not key.startswith("_")
    }
    state = state if isinstance(state.get("name"), str) else home(app)
    if app.access() in ("expired", "blocked") and state["name"] not in (
        "delete",
        "access",
        "feedback",
        "feedback_review",
    ):
        return home(app)
    if state["name"] == "report" and app.mode == "tracker":
        return home(app)
    return state


def draft_view(app, draft, *, back=None):
    app.show("draft", id=draft.id, back=back or home(app), fresh=bool(app.source_ids))


def remember_sources(app, draft, *additional):
    sources = dict.fromkeys((*draft.data.get("source_ids", ()), *additional, *app.source_ids))
    if sources:
        app.edit_draft(draft, source_ids=list(sources))


def select_day(app, raw, *, action, **data):
    try:
        return app.resolve_day(raw, clarify=True)
    except AmbiguousDay as error:
        app.show(
            "pick_day",
            matches=[day.id for day in error.matches],
            action=action,
            source_ids=list(app.source_ids),
            **data,
        )
        return None


def queue_recognition(app, key, raw, photo=None, *, draft=None, barcode=None, day=None):
    app.require_diary()
    if not photo and not barcode and not app.settings.polza_key.get_secret_value():
        if draft is None:
            app.show("food_reply", reply="unavailable")
            return
        raise RuleError("Распознавание сейчас недоступно. Еду можно записать вручную.")
    if isinstance(photo, list) and len(photo) > 8:
        raise RuleError("Можно отправить до 8 фотографий за один раз.")
    if len(raw) > 2400:
        raise RuleError("Разделите запрос на несколько коротких сообщений.")
    state = current_screen(app)
    reservation = draft.data.get("reservation") if draft else None
    new_photos = list(dict.fromkeys(photo if isinstance(photo, list) else [photo] if photo else []))
    label_photo = bool(
        new_photos
        and draft
        and (
            draft.data.get("awaiting_label")
            or draft.data.get("pending")
            or draft.data.get("label_record")
        )
        and draft.kind != "meal"
    )
    previous_photos = (
        [item for item in draft.data.get("photos", []) if item not in new_photos] if draft else []
    )
    if label_photo:
        previous_photos = []
    history_limit = min(4, 8 - len(new_photos))
    history = [*previous_photos[:2], *previous_photos[2:][-2:]][:history_limit]
    photos = list(dict.fromkeys([*history, *new_photos]))
    previous_turns = draft.data.get("turns", []) if draft else []
    pending_question = draft.data.get("question") if draft else None
    explicit_dates = re.findall(
        r"\b(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|позавчера|вчера|сегодня|завтра|послезавтра)\b",
        raw,
        re.IGNORECASE,
    )
    mentioned_day = (
        date_value(explicit_dates[0], app.diary_today)
        if len(explicit_dates) == 1 and not is_question(raw)
        else None
    )
    fallback_day = (draft.data.get("day") if draft else None) or app.day_at(app.now).id
    if day:
        try:
            fallback_day = app.resolve_day(day, clarify=True).id
        except AmbiguousDay:
            fallback_day = day
    if draft is None:
        draft = app.draft("food", items=[], day=fallback_day, processing=True)
        if state["name"] == "form":
            state = state_back(app, state)
    back = state_back(app, state) if state.get("id") == draft.id else state
    app.edit_draft(draft, processing=True, request_photos=new_photos, turns=previous_turns)
    app.show("draft", id=draft.id, back=back, fresh=True)
    app.job(
        "recognize",
        key,
        {
            "text": raw,
            "photo": photos or None,
            "new_photos": len(new_photos),
            "label_photo": label_photo,
            "turns": previous_turns,
            "clarification": pending_question,
            "initial": bool(
                not draft.data.get("items")
                and not pending_question
                and not previous_turns
                and not previous_photos
                and not draft.data.get("awaiting_label")
                and not draft.data.get("pending")
            ),
            "barcode": barcode,
            "draft": draft.id,
            "version": draft.version,
            "reservation": reservation,
            "mode": app.mode,
            "default_day": fallback_day,
            "mentioned_day": mentioned_day,
            "calendar_today": app.diary_today.isoformat(),
            "entry_mode": draft.kind,
            "revision": app.presentation.revision,
        },
    )


def profile_menu(app):
    return {"name": "profile", "back": {"name": "settings", "back": home(app)}}


def questionnaire_answers(app):
    answers = app.profile.model_dump(mode="json", exclude_none=True)
    return {**answers, "risk": app.profile.risk, "personalization": True}


def onboard_button(app, option):
    state = app.account.questionnaire
    if state is None or app.access() in ("expired", "blocked"):
        raise RuleError("Анкета недоступна.")
    _, _, field = onboarding_step(app, state)
    if field == "review" and option == "confirm":
        profile, target, pins, note, keep = planned_profile(app)
        if (
            target is None
            and not keep
            and profile_mode(profile, app.today, synthetic=app.settings.synthetic) != "tracker"
        ):
            raise RuleError(note or "Проверьте ответы, чтобы рассчитать цель.")
        first_time = not app.profile
        app.confirm_profile(profile, target, pins)
        if first_time:
            show_state(app, home(app), fresh=True, notice=TRACKER_COPY if profile.risk else None)
        else:
            show_state(app, profile_menu(app), fresh=True)
        return
    if field == "review" and option == "fix":
        app.show("onboard_edit", back={"name": "onboard"})
        return
    if field == "review" and option == "reset_pins":
        app.account.questionnaire = {**state, "_reset_pins": True}
    else:
        choices = {
            "risk": {
                "pregnancy": "pregnancy",
                "lactation": "lactation",
                "eating_disorder": "eating_disorder",
                "none": None,
            },
            "activity": {value: value for value in ACTIVITIES},
            "strength": {"no": False, "yes": True, "skip": None},
            "goal": {"maintain": "maintain", "lose": "lose", "gain": "gain"},
            "sex": {"male": "male", "female": "female"},
            "zone": {"moscow": "Europe/Moscow", "novosibirsk": "Asia/Novosibirsk"},
        }
        if option in choices.get(field, {}):
            value = choices[field][option]
        else:
            raise RuleError("Выберите значение на текущем экране.")
        updated = {**state, field: value}
        if field == "strength":
            updated.update(strength=value, _strength_resolved=True)
            if value is False:
                updated["strength_sessions"] = 0
        if field == "activity":
            updated["activity_source"] = "chosen"
        if field == "goal" and value != state.get("goal"):
            updated.pop("goal_weight", None)
            updated.pop("pace", None)
        updated.pop("_question", None)
        updated.pop("_pending_key", None)
        updated.pop("_edit_field", None)
        updated.pop("_clarification_input", None)
        app.account.questionnaire = normalize_activity(updated)
    app.show("onboard")


def active_draft(app, state):
    draft = app.owned(Draft, state["id"])
    if draft.state != "open" or draft.updated + timedelta(hours=24) <= app.now:
        raise RuleError("Черновик закрыт или устарел.")
    return draft


def remove_pin_options(app, pins, error):
    possible = []
    for key in pins:
        candidate = {k: v for k, v in pins.items() if k != key}
        try:
            app.target_plan(pins=candidate)
        except RuleError:
            continue
        possible.append(key)
    app.show(
        "pin_conflict", pins=pins, options=possible, error=str(error), back={"name": "settings"}
    )


def preview_target(app, pins, *, back=None):
    try:
        draft = app.manual_target_draft(pins)
    except RuleError as error:
        remove_pin_options(app, pins, error)
        return
    remember_sources(app, draft)
    draft_view(app, draft, back=back or {"name": "settings"})


WEEKDAYS = ("понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье")


def configure_schedule(app, kind, value, back):
    app.apply_settings({"schedule": [kind, value]})
    at = f"{value.get('hour', 0):02d}:{value.get('minute', 0):02d}"
    if kind == "report":
        summary = "Отчёты выключены."
        if value["period"]:
            frequency = "Раз в неделю" if value["period"] == 7 else "Раз в две недели"
            summary = f"Отчёт · {frequency.lower()}, в {WEEKDAYS[value['weekday']]} в {at}."
    else:
        days = value.get("weekdays", list(range(7)))
        when = "каждый день" if len(days) == 7 else "в " + ", ".join(WEEKDAYS[day] for day in days)
        summary = (
            f"Напоминание о взвешивании · {when} в {at}."
            if value["enabled"]
            else "Напоминания о взвешивании выключены."
        )
    show_state(app, back, notice=summary)
    app.consume_sources()


def notification_action(app, arg, *, message_id=None):
    key, _, action = arg.partition(":")
    record = app.record("notification", key)
    if (
        not record
        or not app.notification_is_open(record)
        or (message_id is not None and record.data.get("message_id") != message_id)
    ):
        raise RuleError("Это уведомление уже недоступно.")
    actions = [verb for row in record.data["buttons"] for _, verb in row]
    if message_id is None and re.fullmatch(r"[0-9a-f]{1,2}", action):
        index = int(action, 16)
        action = actions[index] if index < len(actions) else ""
    if action not in actions:
        raise RuleError("Это уведомление уже недоступно.")
    state = record.data["state"]
    if state["name"] == "meal_offer":
        offer = app.record("meal_offer", state["offer"])
        if action == "add":
            app.apply_meal({"items": [offer.data["food"]]})
        offer.data = {
            **offer.data,
            "status": "saved" if action == "add" else "declined",
            "answered": app.now.isoformat(),
        }
    else:
        open_notification(app, state, action)
        if action == "weight":
            # Keep the reminder active if the user opens the form and leaves without weighing.
            return
    record.data = {**record.data, "consumed": True}
    if message_id is not None:
        app.retire_obsolete_notifications()


def open_notification(app, state, action):
    back = current_screen(app)
    if state["name"] == "proposal":
        draft = app.owned(Draft, state["draft"])
        if action == "proposal":
            draft_view(app, draft, back=back)
        else:
            row = app.record("proposal", draft.data["proposal"])
            row.data = {**row.data, "dismissed": app.now.isoformat()}
            app.cancel(draft)
            show_state(app, back)
    elif state["name"] == "completeness":
        app.answer_prompt(state["day"], action)
        show_state(app, back)
    elif action.startswith("draft:"):
        draft = app.owned(Draft, action.removeprefix("draft:"))
        if draft.state != "open" or draft.updated + DRAFT_TTL <= app.now:
            show_state(app, home(app), fresh=True)
        else:
            draft_view(
                app, draft, back=state_back(app, back) if back.get("id") == draft.id else back
            )
    elif action == "weight":
        app.show("form", field="weight", day=state["reminder"]["day"], back=back, reminder=True)
    elif action == "report":
        app.show("report", id=state["id"], back=back)
    elif action == "how":
        app.show("how", back=back)


def callback(app, action):
    state = current_screen(app)
    name = state["name"]
    verb, _, arg = action.partition(":")
    if verb == "recover":
        app.require_diary()
        app.show("recovery", fresh=True)
    elif verb == "notify":
        notification_action(app, arg)
    elif verb == "pilot_continue" and name == "pilot_intro":
        app.account.settings = {**app.account.settings, "pilot_intro": True}
        app.show("start", fresh=True)
    elif verb == "weight_opt" and name == "weight_opt_in" and app.can_weigh:
        if arg == "yes":
            app.show("form", field="reminder", back=state, initial=True)
        elif arg == "no":
            show_state(app, home(app), fresh=True)
        else:
            raise RuleError("Выберите действие на текущем экране.")
    elif verb == "current":
        show_state(app, home(app) if name == "notice" else state)
    elif verb == "more":
        if name not in ("access", "start", "onboard", "onboard_edit"):
            app.require_diary()
        show_state(app, state, more=True, notice=None, error=None)
    elif verb == "access":
        app.show("access", back=state)
    elif verb == "legal" and name == "start":
        app.show("legal", back=state)
    elif verb == "how":
        app.show("how", back=state)
    elif verb == "data_export" and name == "access" and app.profile:
        app.job("data_export", uid(), {})
        show_state(app, state, notice="Готовлю файл с вашими данными.")
    elif verb == "delete":
        app.show("delete", back=state)
    elif verb == "delete_yes" and name == "delete":
        return "delete"
    elif verb == "back":
        if name == "draft":
            app.cancel(active_draft(app, state))
        if state.get("more"):
            state.pop("more")
            show_state(app, state)
        else:
            show_state(app, state_back(app, state))
    elif verb == "today":
        if (
            name == "draft"
            and (draft := app.db.get(Draft, state.get("id")))
            and draft.owner == app.owner
            and draft.state == "open"
        ):
            app.cancel(draft)
        show_state(app, home(app))
    elif verb == "cancel":
        if name == "draft":
            app.cancel(active_draft(app, state))
        if name in ("onboard", "onboard_edit"):
            answers = app.account.questionnaire or {}
            if name == "onboard" and answers.get("_edit_field"):
                app.account.questionnaire = {
                    k: v for k, v in answers.items() if not k.startswith("_")
                }
                app.show("onboard")
            elif not app.profile:
                app.account.questionnaire = {
                    k: v for k, v in answers.items() if not k.startswith("_")
                }
                show_state(app, home(app))
            else:
                app.account.questionnaire = None
                show_state(app, profile_menu(app))
        else:
            show_state(app, state_back(app, state))
    elif verb == "restart" and (
        name == "profile"
        or (
            name == "start"
            and not app.profile
            and app.account.questionnaire is not None
            and not app.settings.published_legal_version
        )
    ):
        app.account.questionnaire = {}
        app.show("onboard")
    elif verb == "onboard":
        if name == "pilot_intro":
            return
        if app.access() in ("expired", "blocked"):
            show_state(app, home(app))
        elif name == "settings" and app.profile:
            show_state(app, profile_menu(app))
        else:
            if name == "start":
                version = app.settings.published_legal_version
                if arg != version:
                    app.show("start", fresh=True)
                    return
                if version and app.record("legal_acceptance", version) is None:
                    app.record(
                        "legal_acceptance",
                        version,
                        {
                            "version": version,
                            "accepted_at": app.now.isoformat(),
                            "links": app.settings.legal_links,
                        },
                    )
            if app.account.questionnaire is None:
                app.account.questionnaire = {}
            app.show("onboard")
    elif verb == "ob" and name == "onboard":
        onboard_button(app, arg)
    elif verb == "ob_review" and name == "onboard_edit":
        app.show("onboard")
    elif verb == "ob_edit" and name in ("profile", "onboard_edit"):
        answers = questionnaire_answers(app) if name == "profile" else app.account.questionnaire
        if arg not in {name for group in onboarding_groups(app, answers or {}) for name in group}:
            raise RuleError("Выберите ответ, который хотите исправить.")
        if name == "profile":
            app.show("profile_field", field=arg, back=state)
        else:
            app.account.questionnaire = {**(answers or {}), "_edit_field": arg}
            app.show("onboard")
    elif verb == "profile_pick" and name == "profile_field":
        profile_input(app, state, arg)
    elif verb == "profile_confirm" and name == "profile_field" and state.get("proposed"):
        profile = ProfileData.model_validate(state["proposed"])
        pins = app.target_preferences()
        unchanged = (
            app.same_estimation_inputs(app.profile, profile)
            and (profile.goal, profile.goal_weight, profile.pace, profile.weight)
            == (app.profile.goal, app.profile.goal_weight, app.profile.pace, app.profile.weight)
            and profile_mode(profile, app.today, synthetic=app.settings.synthetic) == app.mode
        )
        target = None
        if (
            not unchanged
            and profile_mode(profile, app.today, synthetic=app.settings.synthetic) != "tracker"
        ):
            target, _ = app.target_plan(profile, pins=pins)
        app.confirm_profile(profile, target, pins)
        show_state(app, state, proposed=None, value=None, notice="Изменение сохранено.")

    elif verb == "feedback":
        if not feedback_allowed(app):
            raise RuleError("Раздел недоступен.")
        if name in ("feedback", "feedback_review"):
            show_state(app, state, error=None)
            return
        context = diagnostic_context(app, state)
        if name == "voice_status":
            state = state_back(app, state)
        app.show("feedback", context=context, back=state, text="", photos=[], fresh=True)
    elif verb == "feedback_send" and name == "feedback_review":
        if not feedback_allowed(app):
            raise RuleError("Раздел недоступен.")
        entries = diagnostic_context(app, state)["actions"]
        context = state["context"]
        recent = {
            (item["operation"], item.get("attempt")): item
            for item in (*context["actions"], *entries)
        }
        feedback = app.record(
            "feedback",
            uid(),
            {
                "audience": "beta",
                "text": state.get("text", ""),
                "context": {**context, "actions": list(recent.values())[-20:]},
                "photos": state.get("photos", []),
            },
        )
        app.acknowledge(
            f"feedback:{feedback.id}",
            {"name": "feedback_ack", "text": "Отзыв отправлен."},
            sources=state.get("source_ids", ()),
        )
        origin = state_back(app, state)
        if origin["name"] == "draft":
            draft = app.db.get(Draft, origin["id"])
            if not draft or draft.state != "open":
                origin = state_back(app, origin)
        show_state(app, origin, fresh=True)
    elif verb == "limit" and name == "admin" and arg in LIMITS:
        require_admin(app)
        app.show("admin_limit", limit=arg, back=state)
    elif verb in ("owner", "feedback_item", "feedback_page", "feedback_export"):
        owner_action(app, state, verb, arg)
    else:
        app.require_diary()
        diary_callback(app, state, name, verb, arg)
    return None


def feedback_input(app, state, raw, photo):
    if not feedback_allowed(app):
        raise RuleError("Раздел недоступен.")
    photos = [photo] if isinstance(photo, str) else photo or []
    images = list(dict.fromkeys([*state.get("photos", []), *photos]))
    body = "\n".join(part for part in (state.get("text"), raw) if part)
    if len(images) > 10 or len(body) > 2000:
        raise RuleError("В отзыве поместится до 10 фото и 2000 символов.")
    app.show(
        "feedback_review",
        text=body,
        photos=images,
        context=state["context"],
        back=state["back"],
        source_ids=[*state.get("source_ids", ()), *app.source_ids],
    )


def owner_action(app, state, verb, arg):
    require_admin(app)
    if verb == "feedback_export" and state["name"] == "owner":
        rows = feedback_rows(app, key=arg or None)
        if not rows:
            raise RuleError("Нет отзывов для выгрузки.")
        app.job("feedback_export", uid(), {"ids": [row.id for row in rows]})
        show_state(app, state, notice="Готовлю архив отзывов.")
    elif verb == "feedback_page" and state["name"] == "owner" and not state.get("id"):
        show_state(app, state, offset=int(arg), more=False)
    elif verb == "feedback_item" and state["name"] == "owner" and feedback_rows(app, key=arg):
        app.show("owner", id=arg, back=state)
    elif verb == "owner" and state["name"] == "admin":
        app.show("owner", back=state)
    else:
        raise RuleError("Раздел недоступен.")


def diary_callback(app, state, name, verb, arg):
    if verb == "chart_theme" and name == "settings":
        app.account.settings = {
            **app.account.settings,
            "dark_charts": not app.account.settings.get("dark_charts", True),
        }
        show_state(app, state)
    elif verb == "reset_pins" and name == "form" and state["field"] == "pins":
        preview_target(app, {}, back=state)
    elif verb == "saved_history" and name == "form" and state["field"] == "food":
        app.show("diary", select_meal=True, back=state)
    elif verb == "risk_yes" and name == "risk":
        app.confirm_risk(state["risk"])
        app.show("today", notice=TRACKER_COPY)
    elif verb == "drop_pin" and name == "pin_conflict":
        if arg not in state["options"]:
            raise RuleError("Закрепление недоступно.")
        preview_target(app, {k: v for k, v in state["pins"].items() if k != arg})
    elif verb in (
        "diary",
        "measurements",
        "meals",
        "settings",
        "stats",
        "schedule",
        "reminders",
        "clear",
    ):
        if verb == "schedule":
            app.require_personal()
        if verb == "stats" and getattr(app, "neutral_diary", False):
            raise RuleError(TRACKER_COPY)
        if verb == "measurements" and not app.can_weigh:
            raise RuleError(TRACKER_COPY)
        app.show(verb, back=state if state["name"] != verb else state_back(app, state))
    elif verb == "review_goal":
        app.require_personal()
        if app.account.questionnaire is None:
            answers = questionnaire_answers(app)
            for key in ("goal", "pace", "goal_weight"):
                answers.pop(key, None)
            app.account.questionnaire = answers
        app.show("onboard")
    elif verb == "clear_yes" and name == "clear":
        app.clear()
        note = "Дневник очищен."
        if app.mode != "tracker" and not app.account.observation.get("initial"):
            note += " Для новой оценки обновите анкету и подтвердите исходный вес."
        app.show("today", notice=note)
    elif verb == "intake_status" and name == "diary" and not state.get("select_meal"):
        if arg not in ("incomplete", "clear"):
            raise RuleError("Выберите статус дня.")
        day = app.resolve_day(state.get("day"))
        app.set_intake_status(day.id, "incomplete" if arg == "incomplete" else None)
        show_state(app, state)
    elif verb in ("prev", "next", "page"):
        offset = int(arg) if verb == "page" else 0
        day = (
            app.resolve_day(state.get("day"))
            if verb == "page"
            else app.adjacent(app.owned(Day, arg), -1 if verb == "prev" else 1)
        )
        app.show(
            name,
            day=day.id,
            offset=offset,
            select_meal=state.get("select_meal"),
            back=state_back(app, state),
        )
    elif verb in ("entry", "meal"):
        row = app.owned(Entry if verb == "entry" else SavedMeal, arg)
        if verb == "entry" and name == "diary" and state.get("select_meal") and row.kind == "food":
            draft_view(
                app,
                app.draft("meal", items=[row.data]),
                back=state_back(app, state).get("back") or state,
            )
        else:
            app.show(verb, id=arg, back=state)
    elif verb == "meal_page" and name == "meals":
        show_state(app, state, offset=int(arg), notice=None, error=None, more=False)
    elif verb == "form":
        day = state.get("day")
        if name == "entry":
            day = app.owned(Entry, state["id"]).day
        app.show("form", field=arg, day=day, back=state)
    elif verb in ("remove_entry", "save_meal", "repeat_entry") and name == "entry":
        entry = app.owned(Entry, state["id"])
        if verb == "repeat_entry":
            if entry.kind != "food":
                raise RuleError("Можно повторно записать только еду.")
            draft = app.new_food([Food.from_snapshot(entry.data)])
        elif verb == "save_meal":
            if entry.kind != "food":
                raise RuleError("Можно сохранить только блюдо.")
            draft = app.draft("meal", items=[entry.data])
        else:
            draft = app.draft("delete_entry", entry=entry.id, base=entry.version, day=entry.day)
        draft_view(app, draft, back=state)
    elif verb in ("use_meal", "edit_meal", "remove_meal") and name == "meal":
        meal = app.owned(SavedMeal, state["id"])
        if verb == "use_meal":
            app.receipt(app.record_food([meal.data], day=app.day_at(app.now), meal=meal))
            show_state(app, home(app), fresh=True)
            return
        elif verb == "edit_meal":
            draft = app.draft(
                "meal",
                meal_id=meal.id,
                base=meal.version,
                items=[meal.data],
                name=meal.data["name"],
                old_items=[meal.data],
                unchanged=True,
            )
        else:
            draft = app.draft(
                "meal",
                meal_id=meal.id,
                base=meal.version,
                old_items=[meal.data],
                delete=True,
                summary="Сохранённое блюдо будет удалено.",
            )
        draft_view(app, draft, back=state)
    elif verb == "draft":
        draft_view(app, app.owned(Draft, arg), back=state)
    elif verb == "dismiss" and name == "draft":
        draft = active_draft(app, state)
        if key := draft.data.get("proposal"):
            row = app.record("proposal", key)
            if row:
                row.data = {**row.data, "dismissed": True}
        app.cancel(draft)
        app.show("stats")
    elif verb == "revise" and name == "draft":
        draft = active_draft(app, state)
        app.show(
            "draft",
            id=draft.id,
            back=state_back(app, state),
            notice="Напишите исправление. Для нескольких позиций можно указать номер: «2: 150 г».",
        )
    elif verb == "ok" and name == "draft":
        draft = active_draft(app, state)
        if (
            draft.kind == "target"
            and draft.data.get("proposal")
            and (
                draft.data["base"] != app.account.active_target
                or not app.proposal_valid(draft.data)
                or draft.data["profile"] != app.account.profile_version
            )
        ):
            app.cancel(draft)
            current = app.proposal()
            if current:
                draft_view(app, current, back={"name": "stats"})
            else:
                app.show("stats", notice="Предложение устарело. Новая цель пока не предлагается.")
            return
        meal_id = draft.data.get("meal_id")
        removing_meal = draft.kind == "meal" and draft.data.get("delete")
        sources = draft.data.get("source_ids", ())
        batch_key = draft.data.get("source_batch")
        entry = app.owned(Entry, entry_id) if (entry_id := draft.data.get("entry")) else None
        result = app.confirm(draft.id, int(arg))
        if draft.kind in ("food", "measure"):
            if batch_key and (batch := app.record("source_batch", batch_key)):
                confirmed = [app.db.get(Draft, candidate) for candidate in batch.data["drafts"]]
                if all(item and item.state == "confirmed" for item in confirmed):
                    sources = [*sources, *batch.data["sources"]]
                    app.db.delete(batch)
            app.receipt(result, sources=sources)
            show_state(app, home(app), fresh=True)
        elif draft.kind in ("edit", "delete_entry", "move"):
            app.consume_sources(sources)
            notices = {
                "food": "Еда добавлена в дневник.",
                "edit": "Запись обновлена.",
                "measure": "Измерение сохранено.",
                "delete_entry": "Запись удалена.",
                "move": "Запись перенесена.",
            }
            section = state_back(app, state).get("back") or {"name": "diary"}
            destination = (
                "measurements"
                if section["name"] == "measurements" or entry and entry.kind != "food"
                else "diary"
            )
            app.show(
                destination,
                day=result["day"],
                notice=notices[draft.kind],
                back=section.get("back") or home(app),
            )
        else:
            app.consume_sources(sources)
            if (
                draft.kind == "settings"
                and state_back(app, state).get("name") == "schedule"
                and (state_back(app, state).get("initial"))
            ):
                app.show("reminders", notice="Настройки отчётов сохранены.", back=home(app))
            else:
                back = state_back(app, state)
                if (
                    back["name"] == "meal"
                    and draft.kind == "meal"
                    and not app.db.get(SavedMeal, back["id"])
                ):
                    back = {"name": "meals"}
                if draft.kind == "meal":
                    notice = "Блюдо удалено." if removing_meal else "Изменения сохранены."
                elif draft.kind == "target":
                    notice = "Дневная цель обновлена."
                else:
                    notice = "Настройки сохранены."
                if draft.kind == "meal" and not removing_meal and not meal_id:
                    app.show("meal_saved", dish=result["meal_name"], back=back, fresh=True)
                else:
                    show_state(app, back, notice=notice)
    elif verb == "pick" and name == "draft":
        draft = active_draft(app, state)
        if arg not in draft.data.get("ambiguous", []):
            raise RuleError("Выберите дату на текущем экране.")
        app.edit_draft(draft, day=arg, ambiguous=None)
        draft_view(app, draft, back=state_back(app, state))
    elif verb == "pick" and name == "pick_day":
        if arg not in state["matches"]:
            raise RuleError("Выберите дату на текущем экране.")
        if state["action"] == "diary":
            target = state.get("section", "diary")
            app.show(
                target, day=arg, select_meal=state.get("select_meal"), back=state.get("parent")
            )
            app.consume_sources(state.get("source_ids", ()))
        elif state["action"] == "measure":
            draft = app.new_measure(state["metric"], state["value"], day=arg)
            remember_sources(app, draft, *state.get("source_ids", ()))
            draft_view(app, draft, back=state_back(app, state))
        elif state["action"] == "move":
            e = app.owned(Entry, state["entry"])
            draft = app.new_move(e.id, arg)
            remember_sources(app, draft, *state.get("source_ids", ()))
            draft_view(app, draft, back=state_back(app, state))
    elif verb == "ref" and name == "draft":
        reference_action(app, active_draft(app, state), arg)
    elif verb == "chart":
        if getattr(app, "neutral_diary", False) or arg == "estimate" and app.mode == "tracker":
            raise RuleError(TRACKER_COPY)
        app.show("chart", metric=arg, period=state.get("period", 30), back={"name": "stats"})
    elif verb == "chart_toggle" and name == "chart" and arg in METRICS:
        selected = list(state.get("metrics") or [state["metric"]])
        if arg in selected:
            if len(selected) > 1:
                selected.remove(arg)
        else:
            selected.append(arg)
        show_state(app, state, metric=selected[0], metrics=selected)
    elif verb == "range" and name == "chart":
        show_state(app, state, period=int(arg), notice=None, error=None, more=False)
    elif verb in ("proposal", "proposal_kcal"):
        draft = app.proposal(change_calorie_pin=verb == "proposal_kcal")
        if draft:
            draft_view(app, draft, back={"name": "stats"})
        else:
            app.show("stats", notice="Новая цель пока не предлагается.")
    elif verb in ("report", "report_now"):
        app.require_personal()
        if verb == "report_now":
            from nutrium.scheduling import request_report

            arg = request_report(app).id
        app.show("report", id=arg, back={"name": "stats"})
    elif verb == "period" and name == "schedule":
        if arg == "0":
            configure_schedule(app, "report", {"period": 0}, state)
        else:
            app.show("form", field="schedule", period=int(arg), back=state)
    elif verb == "report_default" and name == "form" and state["field"] == "schedule":
        configure_schedule(
            app,
            "report",
            {"period": state["period"], "weekday": 6, "hour": 19, "minute": 0},
            state_back(app, state),
        )
    elif verb == "reminder":
        if arg != "weight" or not getattr(app, "can_weigh", True):
            raise RuleError("Это напоминание недоступно.")
        app.show("reminder", kind=arg, back=state)
    elif verb == "reminder_off" and name == "reminder":
        configure_schedule(app, state["kind"], {"enabled": False}, state)
    else:
        raise RuleError("Экран устарел. Откройте текущий экран.")


def log_measurement(app, kind, value, day, *, back=None, keep_screen=False):
    selected = select_day(app, day, action="measure", metric=kind, value=value, back=back)
    if selected is None:
        return
    record = (
        app.log_weight(value, day=selected.id)
        if kind == "weight"
        else app.new_measure(kind, value, day=selected.id)
    )
    if isinstance(record, Draft):
        if not keep_screen:
            remember_sources(app, record)
        draft_view(app, record, back=back)
    else:
        app.receipt({"day": record.day, "ids": [record.id]}, sources=() if keep_screen else None)
        if not keep_screen:
            show_state(app, home(app), fresh=True)


def schedule_input(app, kind, raw, *, period=None):
    lower = raw.casefold().replace("ё", "е")
    if re.search(
        r"\b(?:отключ|выключ|не присылай|не напоминай|без напоминаний|без отчетов)", lower
    ):
        return {"period": 0} if kind == "report" else {"enabled": False}
    days = [i for i, stem in enumerate(WEEKDAY_STEMS) if stem in lower]
    if "по будням" in lower:
        days = list(range(5))
    elif "по выходным" in lower:
        days = [5, 6]
    hour, minute = parse_clock(lower)
    if kind == "report":
        if match := re.match(r"^([1-7]);", lower):
            days = [int(match[1]) - 1]
        if len(days) > 1:
            raise RuleError("Выберите один день недели для отчёта.")
        existing = app.account.settings.get("report", {})
        return {
            "period": period or (14 if "две недели" in lower else 7),
            "weekday": days[0] if days else existing.get("weekday", 6),
            "hour": hour,
            "minute": minute,
        }
    return {"enabled": True, "weekdays": days or list(range(7)), "hour": hour, "minute": minute}


def manual_form(app, state, raw, key, photo):
    field = state["field"]
    back = state_back(app, state)
    context = back["name"]
    day = state.get("day")
    if field in ("food", "recipe"):
        if field == "recipe":
            food, recipe = recipe_input(raw)
        else:
            food, recipe = (manual_food(raw) if not photo else None), None
        entry = app.owned(Entry, back["id"]) if context == "entry" else None
        meal = app.owned(SavedMeal, back["id"]) if context == "meal" else None
        items = [food.snapshot()] if food else []
        draft = None
        if entry:
            draft = app.draft(
                "edit",
                entry=entry.id,
                base=entry.version,
                day=entry.day,
                items=items,
            )
        elif context in ("meal", "meals"):
            draft = app.draft(
                "meal",
                meal_id=meal.id if meal else None,
                base=meal.version if meal else None,
                recipe=recipe,
                name=state.get("meal_name"),
                old_items=[meal.data] if meal else [],
                items=items,
            )
        if food:
            draft = draft or app.new_food([food], day=day)
            remember_sources(app, draft, *state.get("source_ids", ()))
            draft_view(app, draft, back=back)
        else:
            if draft:
                remember_sources(app, draft, *state.get("source_ids", ()))
                app.edit_draft(draft, processing=True)
                draft_view(app, draft, back=back)
            queue_recognition(app, key, raw, photo, draft=draft, day=day)
    elif field in ("weight", "height"):
        value, explicit = measure_input(raw, app.diary_today)
        if state.get("reminder") and (
            day != app.day_at(app.now).id
            or any(entry.kind == "weight" for entry in app.entries(app.resolve_day(day)))
        ):
            raise RuleError("Это напоминание уже недоступно. Откройте главное меню.")
        log_measurement(app, field, value, explicit or day, back=back)
    elif field in ("quantity", "nutrition", "ratio", "move"):
        if context == "meal":
            meal = app.owned(SavedMeal, back["id"])
            food = Food.from_snapshot(meal.data)
            amount, unit = quantity(raw)
            draft = app.new_food([food.change(amount=amount, unit=unit or food.unit)], meal=meal.id)
        else:
            entry = app.owned(Entry, back["id"])
            if field == "move":
                target = select_day(
                    app, date_value(raw, app.diary_today), action="move", entry=entry.id, back=back
                )
                if not target:
                    return
                draft = app.new_move(entry.id, target.id)
            else:
                food = Food.from_snapshot(entry.data)
                if field == "quantity":
                    amount, unit = quantity(raw)
                    food = food.change(amount=amount, unit=unit or food.unit)
                elif field == "ratio":
                    food = food.change(density=number(raw))
                else:
                    food = food.correct(metric_input(raw))
                draft = app.draft(
                    "edit",
                    entry=entry.id,
                    base=entry.version,
                    day=entry.day,
                    items=[food.snapshot()],
                )
        remember_sources(app, draft)
        draft_view(app, draft, back=back)
    elif field == "date":
        section = context if context in ("diary", "measurements") else "diary"
        parent = back.get("back") or home(app)
        if day := select_day(
            app,
            date_value(raw, app.diary_today),
            action="diary",
            back=back,
            section=section,
            parent=parent,
            select_meal=back.get("select_meal"),
        ):
            app.show(section, day=day.id, select_meal=back.get("select_meal"), back=parent)
            app.consume_sources()
    elif field == "search":
        app.show("meals", query=raw[:100], back=state_back(app, back))
        app.consume_sources()
    elif field in ("clock", "day_start"):
        change_clock(app, raw, back, field=field)
    elif field == "pins":
        pins = app.target_preferences()
        if raw.strip().casefold() == "сбросить":
            pins.clear()
        else:
            pins.update(
                metric_input(raw, integer=True)
                if "=" in raw
                else goal_metrics(raw) or metric_input(raw, integer=True)
            )
        preview_target(app, pins, back=state)
    elif field in ("schedule", "reminder"):
        kind = "report" if field == "schedule" else "weight"
        configure_schedule(
            app,
            kind,
            schedule_input(app, kind, raw, period=state.get("period")),
            home(app) if state.get("initial") else back,
        )
    elif field == "barcode":
        if not photo and not re.fullmatch(r"[0-9]{8,14}", raw.strip()):
            raise RuleError("Введите цифры штрихкода или пришлите фото этикетки.")
        queue_recognition(app, key, raw, photo, barcode=None if photo else raw.strip())


def revise(app, draft, raw, photo, key, *, back=None):
    if photo:
        photos = list(dict.fromkeys(photo)) if isinstance(photo, list) else [photo]
        if draft.data.get("processing") and photos == draft.data.get("request_photos"):
            return
    elif draft.data.get("processing"):
        raise RuleError("Обработка ещё идёт. Попробуйте через несколько секунд.")
    if draft.kind in ("food", "edit", "meal") and not photo and draft.data.get("items"):
        rename = re.fullmatch(
            r"(?:(?:можешь|можно|пожалуйста)[, ]+)?"
            r"(?:переименуй(?:те)?|переименовать|измени(?:ть)? название|назови)"
            r"(?: (?:это )?(?:блюдо|запись|его|её))?\s+(?:(?:в|на)\s+)?(.+?)\s*[.!?]*",
            raw,
            re.IGNORECASE,
        )
        if rename and len(draft.data["items"]) == 1:
            name = rename[1].strip().strip('«»" ').strip()
            food = Food.from_snapshot(draft.data["items"][0]).change(name=name)
            changes = {"items": [food.snapshot()], "unchanged": False}
            if draft.kind == "meal":
                changes["name"] = food.name
            app.edit_draft(draft, **changes)
            remember_sources(app, draft)
            draft_view(app, draft, back=back or state_back(app, current_screen(app)))
            return
    if draft.kind == "measure":
        value, date = measure_input(raw, app.diary_today)
        day = app.resolve_day(date or draft.data.get("day"))
        old = next((e for e in app.entries(day) if e.kind == draft.data["metric"]), None)
        app.edit_draft(
            draft,
            value=value,
            day=day.id if date else draft.data.get("day"),
            versions={day.id: old.version if old else 0},
        )
    elif (
        draft.data.get("awaiting_label")
        and not draft.data.get("pending")
        and not photo
        and re.fullmatch(r"[0-9]{8,14}", raw)
    ):
        queue_recognition(app, key, raw, draft=draft, barcode=raw)
        return
    elif draft.data.get("awaiting_label") and not photo and (food := manual_food(raw)):
        app.edit_draft(
            draft, items=[food.snapshot()], pending=None, question=None, awaiting_label=False
        )
    elif draft.data.get("pending") and not photo:
        pending = draft.data["pending"]
        try:
            if "=" in raw:
                pending = {**pending, "nutrition": {**pending["nutrition"], **metric_input(raw)}}
            else:
                count = re.fullmatch(
                    r"\s*(\d+|одна|один|две|два|три|четыре)\s+штук[аи]?\s*[.!]?", raw.casefold()
                )
                if not count and draft.data.get("question") == "Сколько штук было в порции?":
                    count = re.fullmatch(r"\s*(\d+)\s*[.!]?", raw)
                if count and pending.get("serving_mass"):
                    pieces = (
                        int(count[1])
                        if count[1].isdigit()
                        else {"одна": 1, "один": 1, "две": 2, "два": 2, "три": 3, "четыре": 4}[
                            count[1]
                        ]
                    )
                    pending = {
                        **pending,
                        "amount": pieces * pending["serving_mass"],
                        "unit": "g",
                        "count": pieces,
                    }
                else:
                    amount, unit = quantity(raw)
                    pending = {**pending, "amount": amount, "unit": unit or pending["basis_unit"]}
            apply_label(app, draft, pending)
        except (RuleError, ValidationError, ValueError):
            if "=" in raw:
                raise
            queue_recognition(app, key, raw, draft=draft)
            return
    elif draft.kind in ("food", "edit", "meal"):
        items = draft.data.get("items", [])
        match = re.match(r"^([0-9]+):\s*(.+)", raw)
        index = int(match[1]) - 1 if match else 0
        changes = match[2] if match else raw
        if (
            items
            and not photo
            and not draft.data.get("question")
            and (match or len(items) == 1)
            and (
                (
                    amount_match := re.fullmatch(
                        rf"(?:(?:измени(?:ть)? (?:массу|вес|количество) на|поставь) )?"
                        rf"({NUMBER}\s*(?:{UNIT_RE})?)",
                        changes.rstrip(".!").lower(),
                    )
                )
                or "=" in changes
                or changes.count(";") >= 6
            )
        ):
            if not 0 <= index < len(items):
                raise RuleError("Такой позиции нет в черновике.")
            food = Food.from_snapshot(items[index])
            if "=" in changes:
                food = food.correct(metric_input(changes))
            elif ";" in changes and (manual := manual_food(changes)):
                food = manual
            else:
                amount, unit = quantity(amount_match[1])
                food = food.change(amount=amount, unit=unit or food.unit)
            items = [food.snapshot() if i == index else item for i, item in enumerate(items)]
            app.edit_draft(draft, items=items, estimated=False, uncertainty=None)
        else:
            queue_recognition(app, key, raw, photo, draft=draft)
            return
    else:
        raise RuleError("Откройте черновик, чтобы выбрать доступное действие.")
    if draft.kind == "meal":
        app.edit_draft(draft, unchanged=False)
    state = current_screen(app)
    remember_sources(app, draft)
    draft_view(
        app, draft, back=back or (state_back(app, state) if state.get("id") == draft.id else None)
    )
    app.consume_sources()


def reference_action(app, draft, key):
    if key not in draft.data["candidates"]:
        raise RuleError("Запись недоступна.")
    e = app.owned(Entry, key)
    operation = draft.data["operation"]
    if operation == "move":
        updated = app.new_move(e.id, draft.data["day"])
    else:
        food = Food.from_snapshot(e.data)
        if amount := draft.data.get("amount"):
            food = food.change(amount=amount, unit=draft.data.get("unit") or food.unit)
        if not draft.data.get("without"):
            updated = app.new_food([food], day=draft.data.get("day"))
        else:
            part = next((p for p in food.ingredients if "соус" in p.name.casefold()), None)
            if not part:
                source_day = app.owned(Day, e.day)
                sauce = [
                    Food.from_snapshot(item.data)
                    for item in app.entries(source_day)
                    if item.id != e.id
                    and item.kind == "food"
                    and "соус" in item.data["name"].casefold()
                ]
                if len(sauce) == 1:
                    updated = app.new_food([food])
                    app.edit_draft(
                        updated, summary=f"Повтор блюда без отдельной записи «{sauce[0].name}»."
                    )
                else:
                    queue_recognition(
                        app,
                        f"reference:{draft.id}",
                        "Как вчера, но без соуса",
                        draft=app.new_food([food]),
                    )
                    app.cancel(draft)
                    return
            else:
                actual = food.actual()
                changed = {
                    m: max(0, getattr(actual, m) - getattr(part.actual(), m)) for m in METRICS
                }
                if food.unit == part.unit and part.amount < food.amount:
                    amount, unit = food.amount - part.amount, food.unit
                else:
                    amount, unit = food.amount, food.unit
                updated = app.new_food(
                    [
                        Food(
                            name=f"{food.name[:107]} без соуса",
                            amount=amount,
                            unit=unit,
                            basis_amount=amount,
                            basis_unit=unit,
                            basis=Nutrition(**changed),
                            ingredients=[item for item in food.ingredients if item is not part],
                        )
                    ]
                )
    app.cancel(draft)
    draft_view(app, updated)


def try_reference(app, raw):
    move = re.search(
        r"\bперенеси\s+(.+?)\s+на\s+(вчера|[0-9]{4}-[0-9]{2}-[0-9]{2})", raw, re.IGNORECASE
    )
    repeat = re.match(
        r"^как вчера(?P<without>,?\s+но\s+без\s+соуса)?[.!]?$", raw.strip(), re.IGNORECASE
    )
    if not (move or repeat):
        return False
    if move:
        needle = move[1].casefold().strip()
        stem = needle[:-1] if len(needle) > 4 and needle[-1] in "аяуюое" else needle
        current = app.day_at(app.now)
        recent = [*app.completed(30), current]
        matches = [
            entry
            for day in reversed(recent)
            for entry in app.entries(day)
            if entry.kind == "food" and stem in entry.data["name"].casefold()
        ]
        try:
            target = app.resolve_day(date_value(move[2], app.diary_today), clarify=True).id
        except AmbiguousDay as error:
            draft = app.draft(
                "reference",
                candidates=[e.id for e in matches[:12]],
                day=None,
                operation="move",
                ambiguous=[day.id for day in error.matches],
            )
            draft_view(app, draft)
            return True
    else:
        day = app.resolve_day(date_value("вчера", app.diary_today))
        matches = [entry for entry in app.entries(day) if entry.kind == "food"]
        target = app.day_at(app.now).id
    if not matches:
        raise RuleError("Подходящая запись не найдена. Выберите её в дневнике.")
    draft = app.draft(
        "reference",
        candidates=[e.id for e in matches[:12]],
        day=target,
        operation="move" if move else "repeat",
        without=bool(repeat and repeat["without"]),
    )
    if len(matches) == 1:
        reference_action(app, draft, matches[0].id)
    else:
        draft_view(app, draft)
    return True


def onboard_text(app, raw, key):
    answers = dict(app.account.questionnaire or {})
    _, _, field = onboarding_step(app, answers)
    if field == "review":
        raise RuleError("Подтвердите анкету или выберите «Исправить ответы».")
    values = questionnaire_input(raw, field, app.today)
    if (
        field in ("height", "weight")
        and not values
        and re.fullmatch(r"да(?:[, ]+верно)?[.!]?", raw.strip(), re.IGNORECASE)
        and (question := answers.get("_question"))
        and (
            pair := re.fullmatch(
                rf"({NUMBER})\s+({NUMBER})", answers.get("_clarification_input", "")
            )
        )
        and re.search(r"рост.*вес", question, re.IGNORECASE)
        and all(re.search(rf"(?<!\d){re.escape(value)}(?!\d)", question) for value in pair.groups())
        and 35 <= number(pair[1]) <= 275
        and 2 <= number(pair[2]) <= 700
    ):
        values.update(height=number(pair[1]), weight=number(pair[2]))
    if risk := self_risk(raw):
        values["risk"] = risk
    has_model = bool(app.settings.polza_key.get_secret_value())
    enrich_routine = (
        field == "activity"
        and has_model
        and values.get("activity_source") != "chosen"
        and not values.get("risk")
    )
    if values and not enrich_routine:
        if "goal" in values and values["goal"] != answers.get("goal"):
            answers.pop("goal_weight", None)
            answers.pop("pace", None)
        if (
            values.get("strength") is True
            and values.get("strength_sessions") is None
            and answers.get("strength_sessions") == 0
        ):
            answers["strength_sessions"] = None
        if values.get("training_kind") and answers.get("training_sessions") == 0:
            answers["training_sessions"] = None
        answers.update(values)
        if (
            field in values
            or (field == "birth" and "age_years" in values)
            or (field == "strength" and TRAINING_FIELDS & values.keys())
        ):
            answers.pop("_edit_field", None)
        app.account.questionnaire = validate_questionnaire(normalize_activity(answers), app.today)
        _, _, next_field = onboarding_step(app, answers)
        if next_field != field or field in values:
            answers.pop("_question", None)
            answers.pop("_clarification_input", None)
            answers.pop("_pending_key", None)
            app.account.questionnaire = answers
            app.consume_sources()
            app.show("onboard")
            return
    if field == "risk":
        raise RuleError("Укажите, что важно учесть, или выберите «Особых обстоятельств нет».")
    if field != "birth" and has_model:
        app.account.questionnaire = {**answers, "_pending_key": key}
        app.show("onboard")
        app.job(
            "profile",
            key,
            {
                "text": raw[:1200],
                "field": field,
                "local": values,
                "revision": app.presentation.revision,
            },
        )
    elif values:
        app.consume_sources()
        app.show("onboard")
    else:
        raise RuleError("Ответьте на текущий вопрос текстом или кнопкой.")


def change_clock(app, raw, back, *, field=None):
    current = app.config_at(app.now)
    effective = app.end_of(app.day_at(app.now)).astimezone(ZoneInfo(current.zone))
    zone, minute = app.profile.zone, app.profile.boundary_minute
    parts = re.split(r"[;,]", raw, maxsplit=1)
    if field == "clock":
        zone = parse_zone(raw)
    elif field == "day_start":
        hour, at = parse_clock(raw)
        minute = hour * 60 + at
    elif len(parts) == 2:
        zone = parse_zone(parts[0])
        hour, at = parse_clock(parts[1])
        minute = hour * 60 + at
    else:
        try:
            zone = parse_zone(raw)
        except RuleError:
            hour, at = parse_clock(raw)
            minute = hour * 60 + at
    app.apply_settings({"clock": (zone, minute)})
    app.consume_sources()
    from nutrium.screens import display_date

    if (zone, minute) == (current.zone, current.minute):
        notice = "Настройки времени сохранены."
    else:
        label = display_date(app, effective.date().isoformat()).lower()
        notice = (
            f"Изменение вступит в силу {label} в {effective:%H:%M} по текущему местному времени."
        )
    show_state(app, back, notice=notice, fresh=True)


def explicit_shortcut(app, state, raw):
    text = raw.casefold().replace("ё", "е").strip(".!")
    schedule = (
        "report"
        if re.match(r"^(?:присылай|присылать|не присылай|отключи|выключи) отчет", text)
        else "weight"
        if re.match(r"^(?:напоминай|напомни|не напоминай|отключи напоминания)\b", text)
        and re.search(r"взвеш|вес", text)
        else None
    )
    if schedule:
        configure_schedule(app, schedule, schedule_input(app, schedule, text), state)
        return True
    if match := re.fullmatch(
        r"(?:сделай|покажи|дай) (?:мне )?отчет(?: за (\d+) д(?:ней|ня|ень))?", text
    ):
        from nutrium.scheduling import request_report

        report = request_report(app, int(match[1]) if match[1] else 7)
        app.show("report", id=report.id, back=state)
        app.consume_sources()
        return True
    if match := re.fullmatch(
        rf"повтори\s+(?:(?:такой же|такую же|такое же)\s+)?(.+?),?\s+как\s+"
        rf"(вчера|позавчера)(?:,?\s+но\s+({NUMBER}\s*(?:кг|г|мл)))?",
        raw.strip().rstrip(".!"),
        re.IGNORECASE,
    ):
        source = app.resolve_day(date_value(match[2], app.diary_today), clarify=True)
        needle = label_identity(match[1])
        entries = [
            entry
            for entry in app.entries(source)
            if entry.kind == "food" and needle in label_identity(entry.data["name"])
        ]
        if not entries:
            raise RuleError("Подходящая запись не найдена. Выберите блюдо в истории.")
        amount, unit = quantity(match[3]) if match[3] else (None, None)
        draft = app.draft(
            "reference",
            candidates=[entry.id for entry in entries[:12]],
            day=app.day_at(app.now).id,
            operation="repeat",
            amount=amount,
            unit=unit,
        )
        if len(entries) == 1:
            reference_action(app, draft, entries[0].id)
        else:
            draft_view(app, draft, back=state)
        return True
    if match := re.fullmatch(
        rf"(?:повтори|запиши) (.+?)(?:,? (?:но |порция )({NUMBER}\s*(?:г|кг|мл|порц\.?)))?",
        raw.strip().rstrip(".!"),
        re.IGNORECASE,
    ):
        needle = label_identity(match[1])
        meals = [
            meal
            for meal in app.db.scalars(select(SavedMeal).where(SavedMeal.owner == app.owner))
            if label_identity(meal.data["name"]) == needle
        ]
        if len(meals) > 1:
            raise RuleError(
                "Есть несколько блюд с таким названием. Выберите в разделе «Сохранённые блюда»."
            )
        meal = meals[0] if meals else None
        if meal:
            amount, unit = quantity(match[2]) if match[2] else (None, None)
            food = Food.from_snapshot(meal.data)
            if amount:
                food = food.change(amount=amount, unit=unit or food.unit)
            draft = app.new_food([food], meal=meal.id)
            app.edit_draft(draft, source_ids=list(app.source_ids))
            draft_view(app, draft, back=state)
            return True
    if match := re.fullmatch(
        r"(?:покажи|открой),? (?:историю|что я ел[а]?)\s*(?:за |в )?(.+)?", text
    ):
        value = date_value(match[1], app.diary_today) if match[1] else None
        if day := select_day(app, value, action="diary", back=state, parent=state):
            app.show("diary", day=day.id, back=state)
            app.consume_sources()
        return True
    if match := re.fullmatch(
        r"(?:я )?(?:живу|переехал[а]?) в (.+)|(?:измени|установи) часовой пояс (?:на )?(.+)",
        raw.strip().rstrip(".!"),
        re.IGNORECASE,
    ):
        change_clock(app, match[1] or match[2], state)
        return True
    if re.fullmatch(
        r"(?:покажи|открой) (?:статистику|настройки|мои блюда|сохраненные блюда)", text
    ):
        view = {
            "статистику": "stats",
            "настройки": "settings",
            "мои блюда": "meals",
            "сохраненные блюда": "meals",
        }[text.split(" ", 1)[1]]
        app.show(view, back=state)
        app.consume_sources()
        return True
    if match := re.match(
        r"^(?:измени(?:ть)?|обнови(?:ть)?) (?:мой |мои )?(возраст|рост|цель|активность)"
        r"\b(?:\s+на)?\s*(.*)",
        raw,
        re.IGNORECASE,
    ):
        field = {"возраст": "birth", "рост": "height", "цель": "goal", "активность": "activity"}[
            match[1].casefold()
        ]
        destination = {"name": "profile_field", "field": field, "back": profile_menu(app)}
        if match[2]:
            profile_input(app, destination, match[2])
        else:
            show_state(app, destination, fresh=True)
        return True
    return False


def save_dish_request(app, raw, photo, key):
    request = re.fullmatch(
        r"(?:(?:можешь|можно)\s+)?(?:сохранить|добавить|сохрани|добавь)\s+(?:новое\s+)?блюдо\s+"
        r'[«"]([^»"\n]{1,120})[»"]\s*[.,:?!—-]*\s*(.*)',
        raw,
        re.IGNORECASE | re.DOTALL,
    )
    plain = re.fullmatch(
        r"(?:(?:можешь|можно)\s+)?(?:(?:сохранить|добавить|сохрани|добавь)\s+"
        r"(?:(?:мо[её]|это|новое)\s+)?|(?:записать|запиши)\s+мо[её]\s+)блюдо[.?!]*",
        raw,
        re.IGNORECASE,
    )
    from_list = re.match(
        r"^(?:добавь|добавить|сохрани|сохранить)\s+в сохран[её]нные блюда(?:\s+|$)",
        raw,
        re.IGNORECASE,
    )
    if not (request or plain or from_list):
        return False
    state = {
        "name": "form",
        "field": "food",
        "back": {"name": "meals", "back": home(app)},
        "source_ids": list(app.source_ids),
    }
    description = ""
    if request:
        state["meal_name"] = request[1].strip()
        description = request[2].strip()
    if from_list:
        description = raw[from_list.end() :].strip()
    if description or photo:
        manual_form(app, state, description, key, photo)
    else:
        show_state(app, state)
    return True


def edit_food_input(app, state, raw, photo, key):
    entry = app.owned(Entry, state["id"])
    if entry.kind != "food":
        return False
    draft = app.draft("edit", entry=entry.id, base=entry.version, day=entry.day, items=[entry.data])
    amount = re.fullmatch(
        rf"(?:(?:поставь|измени количество на|количество)\s+)?({NUMBER}\s*(?:г|кг|мл|порц\.?)?)\s*[.!?]*",
        raw,
        re.IGNORECASE,
    )
    if amount and not photo:
        revise(app, draft, amount[1], None, key, back=state)
    elif not photo and "=" in raw:
        revise(app, draft, raw, None, key, back=state)
    else:
        app.edit_draft(draft, processing=True)
        draft_view(app, draft, back=state)
        queue_recognition(app, key, raw, photo, draft=draft)
    return True


def requests_food_edit(raw):
    return (
        re.match(
            r"(?:(?:можешь|можно|не мог бы|не могла бы)\s+)?"
            r"(?:исправ|поправ|измени|замени|уточни|перенес|перенест|постав)[а-яё]*\b",
            raw,
            re.IGNORECASE,
        )
        is not None
    )


def goal_metrics(raw):
    values = {}
    names = {"ккал": "kcal", "бел": "protein", "жир": "fat", "углевод": "carbs"}
    for match in re.finditer(
        r"(?<![\d.,])(\d{1,5})\s*(ккал|(?:г(?:рамм[а-я]*)?\s+)?(?:бел|жир|углевод)[а-я]*)\b",
        raw,
        re.IGNORECASE,
    ):
        key = next((metric for stem, metric in names.items() if stem in match[2].casefold()), None)
        if key:
            values[key] = int(match[1])
    return values


def profile_input(app, state, raw):
    field = state["field"]
    values = questionnaire_input(raw, field, app.today)
    allowed = {
        "birth": {"birth", "age_years", "age_as_of"},
        "goal": {"goal", "goal_weight", "pace"},
        "activity": ROUTINE_FIELDS,
        "strength": TRAINING_FIELDS,
    }.get(field, {field})
    values = {k: v for k, v in values.items() if k in allowed}
    if not values:
        raise RuleError("Укажите новое значение для этого поля.")
    profile_preview(app, state, values)


def profile_preview(app, state, values):
    if "zone" in values:
        values = {**values, "zone": parse_zone(values["zone"])}
    before = app.profile.model_dump(mode="json")
    if "goal" in values and values["goal"] != before["goal"]:
        before.update(goal_weight=None, pace=None)
    if TRAINING_FIELDS & values.keys() and (
        state["field"] == "activity" or "training_kind" in values
    ):
        before.update(dict.fromkeys(TRAINING_FIELDS))
    if state["field"] == "activity" and values.get("activity_source") != "chosen":
        before.update(dict.fromkeys(ROUTINE_FIELDS - TRAINING_FIELDS))
    profile = ProfileData.model_validate(normalize_activity({**before, **values}))
    from nutrium.policy import validate_profile

    validate_profile(profile, app.today)
    app.consume_sources()
    show_state(
        app,
        state,
        proposed=profile.model_dump(mode="json"),
        error=None,
        notice=None,
        fresh=True,
    )


def abandon_screen_operation(app, state):
    """Cancel the unconfirmed operation covered by an explicitly abandoned screen."""
    origin = state
    while isinstance(origin, dict):
        if origin.get("name") == "draft":
            draft = app.db.get(Draft, origin.get("id"))
            if draft and draft.owner == app.owner and draft.state == "open":
                app.cancel(draft)
            break
        origin = origin.get("back")
    pending = app.account.questionnaire
    if pending and pending.get("_pending_key"):
        app.account.questionnaire = {k: v for k, v in pending.items() if k != "_pending_key"}


def message(app, raw, photo, key):
    state = current_screen(app)
    name = state["name"]
    command = command_name(raw) if not photo else None
    if command == "/admin":
        require_admin(app)
        app.show("admin", back=state)
        return
    if command in ("/start", "/menu", "/help"):
        if command == "/start":
            abandon_screen_operation(app, state)
            show_state(app, home(app), fresh=True)
        elif command == "/help" and app.profile and app.access() in ("paid", "trial"):
            show_state(
                app,
                state,
                notice="Опишите еду или пришлите фото."
                + (" Еду также можно записать голосом." if app.settings.voice_available else ""),
            )
        else:
            show_state(app, state)
        return
    if command == "/feedback":
        callback(app, "feedback")
        return
    if command == "/cancel" or (
        not photo
        and re.fullmatch(
            r"отмен(?:а|и|ить)(?:[\s,]+(?:отмен(?:а|и|ить)|удали))*[.!]*", raw, re.IGNORECASE
        )
    ):
        if (
            app.profile
            and app.account.questionnaire is not None
            and name not in ("onboard", "onboard_edit", "voice_status")
        ):
            app.account.questionnaire = None
            show_state(app, profile_menu(app))
        else:
            callback(app, "cancel")
        return
    if command is not None:
        raise RuleError("Команда не найдена. Откройте /menu.")
    if name == "admin_limit":
        if photo:
            raise RuleError("Введите лимит текстом.")
        change_limit(app, state["limit"], raw)
        show_state(app, state_back(app, state), notice="Лимит обновлён.")
        return
    if name in ("feedback", "feedback_review") and (raw or photo) and not command:
        feedback_input(app, state, raw, photo)
        return
    if name == "voice_status":
        state = state_back(app, state)
        show_state(app, state, fresh=True)
        name = state["name"]
    if name == "profile_field":
        if photo:
            raise RuleError("Введите значение текстом или выберите кнопку.")
        profile_input(app, state, raw)
        return
    if name == "onboard":
        if photo:
            raise RuleError("На вопросы анкеты можно ответить текстом или кнопкой.")
        onboard_text(app, raw, key)
        return
    if app.profile and not photo and (risk := self_risk(raw)):
        app.confirm_risk(risk)
        app.account.questionnaire = None
        app.consume_sources()
        app.show("today", notice=TRACKER_COPY)
        return
    if not app.profile:
        show_state(app, home(app))
        return
    app.require_diary()
    if not photo and (risk := uncertain_self_risk(raw)):
        app.show("risk", risk=risk, back=state)
        return
    if (
        not photo
        and name == "entry"
        and (
            match := re.fullmatch(
                r"(?:(?:можешь|можно) )?(?:перенеси(?:те)?|перенести)(?: запись)? (?:на |за |в )?(.+?)\s*[.!?]*",
                raw,
                re.IGNORECASE,
            )
        )
    ):
        day = select_day(
            app, date_value(match[1], app.diary_today), action="move", entry=state["id"], back=state
        )
        if day:
            draft = app.new_move(state["id"], day.id)
            remember_sources(app, draft)
            draft_view(app, draft, back=state)
        return
    if name == "form" and state["field"] not in FOOD_FORMS:
        if photo:
            raise RuleError("Введите значение текстом или выберите кнопку.")
        manual_form(app, state, raw, key, None)
        return
    if name in ("today", "diary", "meals", "draft") and save_dish_request(app, raw, photo, key):
        if (
            name == "draft"
            and (old := app.db.get(Draft, state.get("id")))
            and not old.data.get("items")
        ):
            app.cancel(old)
        return
    if not photo and name in ("today", "diary", "meals", "weight_opt_in", "food_reply"):
        if (
            not is_question(raw)
            and (metrics := goal_metrics(raw))
            and re.search(
                r"\b(?:хочу|цель|установ[а-я]*|выстав[а-я]*|норм[а-я]*)\b", raw, re.IGNORECASE
            )
        ):
            preview_target(app, {**app.target_preferences(), **metrics})
            return
        if (weight := explicit_weight(raw)) and not is_question(raw):
            value, day, rest = weight
            if day:
                day = date_value("вчера" if day == "yesterday" else day, app.diary_today)
            log_measurement(app, "weight", value, day, back=state, keep_screen=bool(rest))
            if rest and not try_reference(app, rest):
                try:
                    food_message(app, state, rest, None, f"{key}:rest")
                except RuleError as error:
                    show_state(app, current_screen(app), notice=str(error))
            return
        if explicit_shortcut(app, state, raw) or try_reference(app, raw):
            return
    food_message(app, state, raw, photo, key)


FOOD_FORMS = ("food", "recipe", "barcode")
FOOD_DRAFTS = ("food", "edit", "meal")
FOOD_SCREENS = ("today", "diary", "weight_opt_in", "recovery")


def food_screen(app, state):
    name = state["name"]
    if name == "form":
        return state["field"] in FOOD_FORMS
    if name == "draft":
        return active_draft(app, state).kind in FOOD_DRAFTS
    if name == "entry":
        return app.owned(Entry, state["id"]).kind == "food"
    return name in (*FOOD_SCREENS, "food_reply")


def food_message(app, state, raw, photo, key):
    app.require_diary()
    name = state["name"]
    draft = active_draft(app, state) if name == "draft" else None
    if draft and draft.kind == "measure" and not photo:
        revise(app, draft, raw, None, key)
        return
    if not food_screen(app, state):
        raise RuleError("Выберите действие на текущем экране или откройте дневник для записи еды.")
    if not photo and (
        explicit_weight(raw)
        or re.match(
            r"^(?:запиши(?:те)? |записать )?(?:мой )?(?:вес|рост)\s*[:=]?\s*\d", raw, re.IGNORECASE
        )
    ):
        raise RuleError("Для записи измерения воспользуйтесь кнопками дневника.")
    if name == "form":
        manual_form(app, state, raw, key, photo)
        return
    if name == "entry":
        edit_food_input(app, state, raw, photo, key)
        return
    if draft and (
        draft.kind != "food"
        or photo
        or not re.match(r"^(?:я )?(?:съел[а]?|выпил[а]?)\b", raw, re.IGNORECASE)
    ):
        revise(app, draft, raw, photo, key)
        return
    waiting = [
        d
        for d in app.open_drafts()
        if d.kind in FOOD_DRAFTS and (d.data.get("question") or d.data.get("pending"))
    ]
    if not photo and len(waiting) == 1 and re.fullmatch(rf"{NUMBER}\s*(?:г|кг|мл|порц\.)?", raw):
        revise(app, waiting[0], raw, None, key)
        return
    day = state.get("day") if name == "diary" else None
    if raw and not photo and (food := manual_food(raw)):
        draft = app.new_food([food], day=day)
        remember_sources(app, draft)
        draft_view(app, draft, back=state)
        return
    if photo or raw:
        barcode = raw if not photo and re.fullmatch(r"[0-9]{8,14}", raw) else None
        queue_recognition(app, key, raw, photo, barcode=barcode, day=day)


def voice_followup_draft(app, state):
    if state["name"] == "draft":
        return active_draft(app, state)
    if state["name"] in (*FOOD_SCREENS, "food_reply"):
        pending = [
            draft
            for draft in app.open_drafts()
            if draft.kind in FOOD_DRAFTS
            and (draft.data.get("question") or draft.data.get("pending"))
        ]
        if len(pending) == 1:
            return pending[0]
    return None


def queue_voice(app, state, voice, key):
    from nutrium.integrations import VOICE_MAX_BYTES, VOICE_MAX_SECONDS

    if state["name"] == "voice_status":
        state = state_back(app, state)
    if not app.settings.voice_available:
        raise RuleError("Голосовой ввод сейчас недоступен. Напишите сообщение.")
    if state["name"] in ("feedback", "feedback_review"):
        raise RuleError("Добавьте отзыв текстом или приложите фото.")
    if state["name"] != "onboard":
        if app.access() == "onboarding":
            raise RuleError("Сначала начните анкету.")
        app.require_diary()
        if not food_screen(app, state):
            raise RuleError("Голосом можно записать еду. Здесь введите значение текстом.")
    elif app.access() in ("blocked", "expired"):
        raise RuleError("Анкета недоступна. Откройте раздел «Доступ».")
    if not 0 < voice["duration"] <= VOICE_MAX_SECONDS or (voice.get("size") or 0) > VOICE_MAX_BYTES:
        raise RuleError("Отправьте голосовое сообщение длиной до двух минут.")
    draft = app.db.get(Draft, state.get("id")) if state["name"] == "draft" else None
    context = (
        "onboard"
        if state["name"] == "onboard"
        else "edit"
        if state["name"] == "entry" or draft and draft.kind in ("meal", "edit")
        else "voice"
    )
    app.show("voice_status", back=state, context=context, fresh=True)
    app.job(
        "voice",
        key,
        {
            "file": voice["file"],
            "context": context,
            "revision": app.presentation.revision,
            "source_ids": list(app.source_ids),
        },
    )


def handle_event(
    factory,
    settings,
    owner,
    key,
    now,
    *,
    raw="",
    photo=None,
    callback_data=None,
    message_id=None,
    bot_message=False,
    source_ids=(),
    voice=None,
):
    with factory.begin() as db:
        command = command_name(raw) if not (callback_data or photo or voice) else None
        create = command in ("/start", "/menu", "/help") or (
            command == "/admin"
            and settings.pilot
            and settings.beta_tools
            and str(owner) in settings.administrator_ids
        )
        app = Diary.for_chat(db, settings, owner, now, create=create)
        if not app:
            return "unknown"
        app.source_ids = tuple(source_ids)
        if event := app.record("event", str(key)):
            return event.data["result"]
        status = "ok"
        state = current_screen(app)
        try:
            with db.begin_nested():
                if voice:
                    queue_voice(app, state, voice, str(key))
                elif callback_data is None:
                    message(app, raw.strip(), photo, str(key))
                else:
                    revision, sep, action = callback_data.partition("~")
                    if sep and revision.startswith("n:"):
                        if not bot_message or message_id is None:
                            status = "stale"
                        else:
                            try:
                                notification_action(
                                    app, f"{revision[2:]}:{action}", message_id=message_id
                                )
                            except RuleError:
                                app.retire_screen(message_id, keyboard_only=True)
                                status = "stale"
                    elif (
                        not sep
                        or not revision.isdigit()
                        or int(revision) != app.presentation.revision
                        or (app.presentation.message_id != message_id)
                    ):
                        delivery = app.screen_job()
                        old = app.presentation.message_id
                        if bot_message and sep and revision.isdigit() and message_id != old:
                            if (
                                delivery
                                and delivery.status == "uncertain"
                                and int(revision) == app.presentation.revision
                                and (old is None or message_id > old)
                                and state["name"] == app.presentation.screen.get("name")
                            ):
                                # Telegram supplied the replacement ID after a lost send response.
                                app.presentation.message_id = message_id
                                app.presentation.screen = {
                                    **app.presentation.screen,
                                    "_visible_menu": screen_menu(state),
                                }
                                delivery.status = "done"
                                if old:
                                    app.retire_screen(old)
                            else:
                                app.retire_screen(message_id)
                        if not delivery or delivery.status not in ("ready", "sending"):
                            show_state(app, state, stale=True)
                        status = "stale"
                    elif callback(app, action) == "delete":
                        app.delete_account()
                        return "deleted"
        except (RuleError, ValidationError, ValueError) as error:
            detail = str(error) if isinstance(error, RuleError) else "Проверьте формат и значения."
            if app.access() in ("expired", "blocked") and state["name"] not in ("access", "delete"):
                state = home(app)
            if state["name"] == "today" and callback_data is None and not command_name(raw):
                app.show("food_reply", reply="error", text=detail, fresh=True)
            else:
                show_state(app, state, error=detail, fresh=callback_data is None)
            status = "error"
        if callback_data is None and app.access() != "blocked":
            app.remember_inputs()
        app.retire_obsolete_notifications()
        app.record("event", str(key), {"result": status})
        if feedback_allowed(app):
            kind = (
                "callback"
                if callback_data is not None
                else "photo"
                if photo
                else "voice"
                if voice
                else "message"
            )
            app.record(
                "diagnostic",
                str(key),
                {
                    "type": kind,
                    "time": now.isoformat(),
                    "operation": str(key),
                    "action": (
                        callback_data.partition("~")[2].partition(":")[0]
                        if callback_data
                        else command_name(raw)
                        if not photo and not voice
                        else None
                    )
                    if status == "ok"
                    and (callback_data or command_name(raw) in SAFE_DIAGNOSTIC_COMMANDS)
                    else None,
                    "screen": state["name"],
                    "next_screen": app.presentation.screen.get("name"),
                    "revision": app.presentation.revision,
                    "version": "0.1.0",
                    "result": status,
                },
            )
        return status
