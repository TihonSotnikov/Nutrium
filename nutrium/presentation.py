"""Telegram adapter state. Application accounts own independent diary data."""

from datetime import datetime, timedelta

from sqlalchemy import func, select

from nutrium.application import DRAFT_TTL, Diary
from nutrium.storage import Day, Draft, Job, Record, TelegramSession


class TelegramDiary(Diary):
    @classmethod
    def for_chat(cls, db, settings, chat, now, *, create=False):
        if db.bind.dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock(1, chat % (2**31))))
        session = db.scalar(select(TelegramSession).where(TelegramSession.chat == chat))
        if session:
            app = cls.open(db, settings, session.owner, now)
            return app
        if not create or settings.pilot and chat not in settings.allowed_ids:
            return None
        # Legacy accounts keep their IDs. New account IDs have no relationship to chat IDs.
        app = cls.create(db, settings, now)
        db.add(TelegramSession(owner=app.owner, chat=chat))
        db.flush()
        return app

    @property
    def presentation(self):
        return self.db.get(TelegramSession, self.owner)

    @property
    def chat(self):
        return self.presentation.chat

    def access(self):
        if self.settings.pilot:
            if not self.presentation or self.chat not in self.settings.allowed_ids:
                return "blocked"
            if self.account.profile:
                return "paid"
        return super().access()

    @classmethod
    def synthetic_account(cls, db, settings, owner, now):
        """Fixture helper for an explicitly selected synthetic identity."""
        if not settings.synthetic:
            raise ValueError("Synthetic settings are required.")
        app = cls.open(db, settings, owner, now, create=True)
        if not app.presentation:
            db.add(TelegramSession(owner=owner, chat=owner))
            db.flush()
        return app

    source_ids = ()
    receipt_sources = ()

    def job(self, kind, key, data, due=None):
        if kind in ("recognize", "profile") and self.source_ids:
            data = {**data, "source_ids": list(self.source_ids)}
        return super().job(kind, key, data, due)

    def receipt(self, result, *, sources=None):
        from nutrium.application import uid
        from nutrium.storage import Day, Entry

        entries = [self.owned(Entry, key) for key in result["ids"]]
        state = {
            "name": "receipt",
            "result": {
                **result,
                "entries": [
                    {
                        "kind": entry.kind,
                        "data": entry.data,
                        "date": self.owned(Day, entry.day).label,
                    }
                    for entry in entries
                ],
            },
        }
        self.acknowledge(f"receipt:{uid()}", state, sources=sources)
        for key in result.get("offers", ()):
            self.acknowledge(f"meal_offer:{key}", {"name": "meal_offer", "offer": key}, sources=())

    def retire_obsolete_notifications(self):
        for record in self.db.scalars(self.records("notification")):
            if not isinstance(record.data, dict):
                continue
            if (message := record.data.get("message_id")) and not self.notification_is_open(record):
                self.retire_screen(message, keyboard_only=True)
                record.data = {**record.data, "message_id": None}

    def acknowledge(self, key, state, *, sources=None):
        sources = tuple(self.source_ids if sources is None else sources)
        self.receipt_sources += sources
        self.job(
            "screen",
            key,
            {
                "background": state,
                "reservation": state.get("reservation"),
                "source_ids": list(sources),
            },
        )

    def consume_sources(self, sources=None):
        for message_id in self.source_ids if sources is None else sources:
            self.retire_screen(message_id, controls=False)

    def screen_job(self):
        return self.db.scalar(
            select(Job).where(
                Job.owner == self.owner,
                Job.generation == self.account.generation,
                Job.kind == "screen",
                Job.key == str(self.presentation.revision),
            )
        )

    def screen_job_data(self, *, fresh=False):
        state = self.presentation.screen
        name = state["name"]
        return {
            "revision": self.presentation.revision,
            "fresh": fresh,
            "personal": name == "report" or name == "chart" and state.get("metric") == "estimate",
            "protected": name
            not in (
                "start",
                "pilot_intro",
                "voice_status",
                "onboard",
                "onboard_edit",
                "access",
                "delete",
                "notice",
                "feedback",
                "feedback_review",
                "owner",
                "admin",
                "admin_limit",
                "legal",
                "how",
            ),
        }

    def show(self, name, *, fresh=False, **data):
        previous = self.presentation.screen
        if not isinstance(previous, dict):
            previous = {}
        self.presentation.revision += 1
        self.presentation.screen = {
            "name": name,
            **data,
            "_visible_menu": previous.get("_visible_menu"),
            "_temporary_id": previous.get("_temporary_id"),
            "_visible_revision": previous.get("_visible_revision"),
            "_input_ids": previous.get("_input_ids", []),
        }
        self.job(
            "screen",
            str(self.presentation.revision),
            self.screen_job_data(fresh=fresh or bool(self.source_ids)),
        )

    def defer_inputs(self, sources):
        pending = dict.fromkeys((*self.presentation.screen.get("_input_ids", ()), *sources))
        for message_id in self.receipt_sources:
            pending.pop(message_id, None)
        if pending or self.presentation.screen.get("_input_ids"):
            self.presentation.screen = {**self.presentation.screen, "_input_ids": list(pending)}

    def remember_inputs(self):
        self.defer_inputs(self.source_ids)
        if self.source_ids:
            self.refresh_screen()

    def refresh_screen(self, *, notice=None):
        """Repost the current screen below a newer chat message without changing its state."""
        if not self.presentation.screen.get("name"):
            return
        if notice:
            self.presentation.screen = {**self.presentation.screen, "notice": notice}
        data = self.screen_job_data(fresh=True)
        if current := self.screen_job():
            if current.status == "sending":
                # A newer input arriving during this send needs a new placement after it.
                current.data = {**current.data, "refresh": True}
            else:
                current.data = data
                if current.status != "ready":
                    current.status, current.due, current.attempts = "ready", self.now, 0
        else:
            self.job("screen", str(self.presentation.revision), data)

    def notification_current(self, state, *, for_delivery=False):
        name = state["name"]
        if name == "meal_offer":
            offer = self.record("meal_offer", state["offer"])
            return bool(offer and self.meal_offer_open(offer))
        if name == "survey":
            # Retire pending notifications and buttons from the discontinued tester survey.
            return False
        if name == "guide":
            return self.access() != "blocked"
        if name not in ("report", "proposal", "completeness") and not state.get("reminder"):
            return True
        if self.access() not in ("paid", "trial"):
            return False
        if name == "report":
            if self.mode == "tracker" or self.db.get(Record, state["id"]) is None:
                return False
            if not for_delivery:
                return True
            due = datetime.fromisoformat(state["scheduled"])
            setting = self.account.settings.get("report", {})
            return (
                setting.get("period")
                and self.config_at(self.now).id == state["clock"]
                and self.now - due < timedelta(hours=24)
                and datetime.fromisoformat(setting["since"]) <= due
            )
        if name == "proposal":
            draft = self.db.get(Draft, state["draft"])
            return bool(
                draft
                and draft.owner == self.owner
                and draft.state == "open"
                and self.proposal_valid(draft.data)
            )
        if name == "completeness":
            day = self.db.get(Day, state["day"])
            return bool(
                self.personal_guidance
                and day
                and day.owner == self.owner
                and day.status is None
                and day.prompt
            )
        if data := state.get("reminder"):
            current = self.day_at(self.now)
            setting = self.account.settings.get("weight", {})
            return (
                self.can_weigh
                and current.id == data["day"]
                and (not data.get("clock") or current.config == data["clock"])
                and setting.get("enabled")
                and setting["since"] <= data["scheduled"]
                and not any(entry.kind == "weight" for entry in self.entries(current))
            )
        return True

    def notification_is_open(self, record):
        data = record.data
        if not isinstance(data, dict):
            return False
        buttons, state = data.get("buttons"), data.get("state")
        if not isinstance(state, dict) or not isinstance(state.get("name"), str):
            return False
        if (
            not isinstance(buttons, list)
            or not buttons
            or any(
                not isinstance(row, list)
                or any(
                    not isinstance(button, (tuple, list))
                    or len(button) != 2
                    or not all(isinstance(part, str) for part in button)
                    for button in row
                )
                for row in buttons
            )
        ):
            return False
        try:
            return (
                record.created > self.now - timedelta(days=30)
                and data.get("generation") == self.account.generation
                and not data.get("consumed")
                and self.notification_current(state)
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

    def notification_buttons(self):
        records = self.db.scalars(
            self.records("notification")
            .where(Record.created > self.now - timedelta(days=30))
            .order_by(Record.created.desc(), Record.id.desc())
        )
        rows = []
        topics = set()
        for record in records:
            if not self.notification_is_open(record):
                continue
            topic = record.data["state"]["name"]
            if topic in topics:
                continue
            topics.add(topic)
            if record.data.get("standalone") or record.data["state"].get("reminder"):
                continue
            index = 0
            for row in record.data["buttons"]:
                visible = []
                for i, (label, action) in enumerate(row):
                    if action.startswith("draft:"):
                        draft = self.db.get(Draft, action.removeprefix("draft:"))
                        if (
                            not draft
                            or draft.owner != self.owner
                            or draft.state != "open"
                            or draft.updated + DRAFT_TTL <= self.now
                        ):
                            continue
                        if (
                            self.presentation.screen.get("name") == "draft"
                            and self.presentation.screen.get("id") == draft.id
                        ):
                            continue
                    visible.append((label, f"notify:{record.key}:{index + i:x}"))
                if visible:
                    rows.append(visible)
                index += len(row)
        return rows

    def retire_screen(self, message_id, *, keyboard_only=False, controls=True):
        key = f"keyboard:{message_id}" if keyboard_only else str(message_id)
        existing = self.db.scalar(
            select(Job.id).where(
                Job.owner == self.owner,
                Job.generation == self.account.generation,
                Job.kind == "screen_cleanup",
                Job.key == key,
            )
        )
        if existing is None:
            data = {"message_id": message_id}
            if not controls:
                data["controls"] = False
            if keyboard_only:
                data["keyboard_only"] = True
            self.job("screen_cleanup", key, data)


def screen_menu(state):
    name = state["name"]
    detail = ""
    if name in ("entry", "meal", "report", "owner"):
        detail = state.get("id") or ""
    elif name == "form":
        detail = state["field"]
    elif name == "reminder":
        detail = state["kind"]
    return f"{name}:{detail}:{'more' if state.get('more') else ''}"
