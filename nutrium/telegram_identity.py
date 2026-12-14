"""Map authenticated Telegram identities to independent application accounts."""

from sqlalchemy import func, select

from nutrium.application import Diary
from nutrium.pilot_access import admitted
from nutrium.storage import TelegramSession


class TelegramDiary(Diary):
    @classmethod
    def for_chat(cls, db, settings, chat, now, *, create=False):
        if db.bind.dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock(1, chat % (2**31))))
        session = db.scalar(select(TelegramSession).where(TelegramSession.chat == chat))
        if session:
            app = cls.open(db, settings, session.owner, now)
            return app
        if not create or not admitted(db, settings, chat):
            return None
        # Legacy accounts keep their IDs. New account IDs have no relationship to chat IDs.
        app = cls.create(db, settings, now)
        db.add(TelegramSession(owner=app.owner, chat=chat))
        db.flush()
        return app

    @property
    def identity(self):
        return self.db.get(TelegramSession, self.owner)

    @property
    def chat(self):
        return self.identity.chat

    def access(self):
        if self.settings.pilot:
            if not self.identity or not admitted(self.db, self.settings, self.chat):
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
        if not app.identity:
            db.add(TelegramSession(owner=owner, chat=owner))
            db.flush()
        return app
