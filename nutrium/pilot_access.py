"""One admission policy for authenticated Mini App, bot and background work."""

from sqlalchemy import func, select

from nutrium.storage import PilotTester, TelegramSession


def admitted(db, settings, chat):
    if not settings.pilot:
        return True
    return (
        chat in settings.administrator_ids
        or (settings.synthetic and chat in settings.legacy_tester_ids)
        or db.get(PilotTester, chat) is not None
    )


def has_account(db, chat):
    return db.scalar(select(TelegramSession.owner).where(TelegramSession.chat == chat)) is not None


def admitted_ids(db, settings):
    ids = set(db.scalars(select(PilotTester.chat))) | settings.administrator_ids
    # Explicit fixture allowlists stay isolated from the real pilot.
    return ids | settings.legacy_tester_ids if settings.synthetic else ids


def add_tester(db, settings, chat):
    if db.bind.dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(3, 2)))
    if admitted(db, settings, chat):
        return False
    db.add(PilotTester(chat=chat))
    return True
