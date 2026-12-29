"""Synthetic accounts for the remaining Round 04 browser journeys."""

from datetime import UTC, datetime, timedelta

from nutrium.mini_service import dispatch
from nutrium.telegram_identity import TelegramDiary

EXPIRED = 70125
SURVEY = 70126
PROPOSAL = 70127
RESTRICTED = 70128
ADMIN = 70129
DEFER = 70130
PROPOSAL_CANCEL = 70131
UPDATE_NOTICE = 70138
WEIGHT_PROMPT = 70141
FORMER_TESTER = 70173
CANCEL_ID = "c" * 32
PROPOSAL_ID = "a" * 32
STALE_ID = "b" * 32


def seed_audit(factory, settings):
    now = datetime.now(UTC)
    profile = {
        "birth": "2000-01-01",
        "sex": "male",
        "height": 180,
        "weight": 75,
        "goal": "maintain",
        "training": "none",
        "training_duration": "none",
        "everyday_routine": "seated_mobile",
        "zone": "Europe/Moscow",
    }
    for chat in (
        EXPIRED,
        SURVEY,
        PROPOSAL,
        RESTRICTED,
        ADMIN,
        DEFER,
        PROPOSAL_CANCEL,
        UPDATE_NOTICE,
        WEIGHT_PROMPT,
        FORMER_TESTER,
    ):
        active_settings = (
            settings.model_copy(update={"pilot": False}) if chat == EXPIRED else settings
        )
        with factory.begin() as db:
            if chat == FORMER_TESTER:
                from nutrium.storage import PilotTester

                db.add(PilotTester(chat=chat))
                db.flush()
            enrolled = now - timedelta(days=7) if chat == PROPOSAL_CANCEL else now
            app = TelegramDiary.for_chat(db, active_settings, chat, enrolled, create=True)
            answers = (
                {**profile, "goal": "lose", "goal_weight": 74}
                if chat == PROPOSAL_CANCEL
                else profile
            )
            preview = dispatch(app, "profile_preview", {"profile": answers})
            dispatch(
                app,
                "profile_confirm",
                {
                    "id": preview["id"],
                    "version": preview["version"],
                    "use_target": True,
                    "scope_version": 1,
                },
            )
            if chat == RESTRICTED:
                app.account.profile = {
                    **app.account.profile,
                    "circumstance_answer": "yes",
                    "risk": "eating_disorder",
                }
            if chat == ADMIN:
                from nutrium.application import uid
                from nutrium.storage import ModelCost

                for provider, cost in (("polza", 2.5), ("nodul", 1.25), ("routerai", 0.75)):
                    db.add(
                        ModelCost(
                            owner=app.owner,
                            task=uid(),
                            attempt=1,
                            created=now,
                            data={
                                "provider": provider,
                                "category": "mini_food",
                                "result": "ok",
                                "cost_rub": cost,
                                "ms": 1500,
                            },
                        )
                    )
                db.add(
                    ModelCost(
                        owner=app.owner,
                        task=uid(),
                        attempt=1,
                        created=now,
                        data={
                            "provider": "nodul",
                            "category": "mini_food",
                            "result": "error",
                            "estimated_cost_rub": 0.3,
                        },
                    )
                )
            if chat == EXPIRED:
                app.account.trial_until = now - timedelta(days=1)
                app.account.paid_until = None
            if chat == FORMER_TESTER:
                app.account.settings = {**app.account.settings, "appearance": "D"}
                db.delete(db.get(PilotTester, chat))
            if chat == WEIGHT_PROMPT:
                for entry in app.entries(app.day_at(now)):
                    if entry.kind == "weight":
                        db.delete(entry)
            if chat == UPDATE_NOTICE:
                app.account.settings = {
                    k: v for k, v in app.account.settings.items() if k != "update_notice_seen"
                }
            if chat in (SURVEY, DEFER):
                app.record("mini_test", "enrolled").created = now - timedelta(days=8)
            if chat == PROPOSAL_CANCEL:
                # This proposal changes the weight goal, even without a new expenditure estimate.
                app.now = now
                for days_ago in (5, 2, 0):
                    app.measure(app.day_at(now - timedelta(days=days_ago)), "weight", 73.9)
                assert app.goal_reached()
            if chat == PROPOSAL:
                estimate = app.target().kcal + 500
                check = app.record(
                    "check",
                    "browser-audit",
                    {
                        "estimate": estimate,
                        "window_end_at": now.isoformat(),
                        "data_version": app.account.observation.get("data_version", 0),
                    },
                )
                app.account.observation = {
                    **app.account.observation,
                    "last": check.id,
                    "published": check.id,
                    "estimate": estimate,
                }
                db.flush()
            if chat in (PROPOSAL, PROPOSAL_CANCEL):
                proposal = app.proposal()
                assert proposal and app.proposal_valid(proposal.data)
                metadata = app.record("proposal", proposal.data["proposal"])
                proposal.id = PROPOSAL_ID if chat == PROPOSAL else CANCEL_ID
                metadata.data = {**metadata.data, "draft": proposal.id}
                if chat == PROPOSAL:
                    stale = app.draft("target", **proposal.data)
                    stale.id = STALE_ID
                    stale.updated = now - timedelta(days=2)

    # Enrolled before yesterday so closed historical days have real targets.
    for chat in range(70159, 70164):
        with factory.begin() as db:
            app = TelegramDiary.for_chat(db, settings, chat, now - timedelta(days=4), create=True)
            preview = dispatch(app, "profile_preview", {"profile": profile})
            dispatch(
                app,
                "profile_confirm",
                {
                    "id": preview["id"],
                    "version": preview["version"],
                    "use_target": True,
                    "scope_version": 1,
                },
            )
