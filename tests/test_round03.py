"""Isolated synthetic history and transient review contracts."""

from test_miniapp_stage2 import FOOD, OWNER, SETTINGS, Client


def test_runtime_fixture_removed_and_isolated_seed_duplicate_safe(factory):
    from datetime import UTC, datetime

    from nutrium.telegram_identity import TelegramDiary
    from validation.round03_fixture import load

    client = Client(factory)
    boot = client.enroll()
    assert "round03_fixture" not in boot
    client.send("round03_fixture_load", status=400)
    assert not client.send("meals")
    assert not [e for e in client.send("diary")["entries"] if e["kind"] == "food"]
    target = client.send("diary")["target"]
    with factory.begin() as db:
        app = TelegramDiary.for_chat(db, SETTINGS, OWNER, datetime.now(UTC))
        result = load(app)
        assert load(app)["already_loaded"]
    assert client.send("diary")["target"] == target
    assert result["days"] == 120
    assert result["food"] > 200
    assert result["weight"] > 50
    assert len(client.send("meals")) == result["meals"]
    points = client.send("history", {"period": 366})
    assert len({p["target"]["kcal"] for p in points if p["target"]}) >= 3
    assert any(p["actual"]["kcal"] is None for p in points)
    assert any(p["actual"]["kcal"] == 0 for p in points)
    assert any(p["completeness"] == "incomplete" and not p["comparable"] for p in points)


def test_abandon_and_direct_entry_updates(factory):
    client = Client(factory)
    client.enroll()
    draft = client.send("new_food", {"items": [FOOD]})
    client.send("abandon_food")
    assert client.send("drafts") == []
    client.send("confirm_food", {**draft, "items": [FOOD]}, status=400)
    client.send("confirm_food", {"items": [FOOD, FOOD]})
    day = client.send("diary")
    entries = [e for e in day["entries"] if e["kind"] == "food"]
    first = entries[0]
    client.send(
        "entry_update",
        {"id": first["id"], "version": first["version"], "food": {**FOOD, "name": "Изменено"}},
    )
    client.send("entry_delete_now", {"id": entries[1]["id"], "version": entries[1]["version"]})
    food = [e for e in client.send("diary")["entries"] if e["kind"] == "food"]
    assert len(food) == 1 and food[0]["data"]["name"] == "Изменено"
    assert client.send("drafts") == []


def test_shared_correction_targets_only_selected_foods(factory, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy import select

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import parse_mini_food
    from nutrium.storage import Job
    from nutrium.worker import claim

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    client.send("recognize", {"text": "Хлеб, яичница и чай"})
    seen = []

    def provider(settings, category, payload, image=None):
        seen.append(payload)
        if not payload.get("review_candidates"):
            result = {
                "candidates": [
                    {"kind": "food", "foods": [{**FOOD, "name": "Хлеб"}]},
                    {
                        "kind": "food",
                        "foods": [{**FOOD, "name": "Яичница"}],
                        "estimated": True,
                        "uncertainty_note": "Количество масла оценено.",
                    },
                    {"kind": "food", "foods": [{**FOOD, "name": "Чай"}]},
                ]
            }
        else:
            refs = {
                group["items"][0]["name"]: group["id"] for group in payload["review_candidates"]
            }
            result = {
                "candidates": [
                    {
                        "kind": "food",
                        "candidate_ref": refs["Хлеб"],
                        "foods": [{**FOOD, "name": "Хлеб", "amount": 100}],
                    },
                    {
                        "kind": "food",
                        "candidate_ref": refs["Яичница"],
                        "foods": [{**FOOD, "name": "Яичница без масла"}],
                    },
                    {"kind": "food", "candidate_ref": "new", "foods": [{**FOOD, "name": "Яблоко"}]},
                ]
            }
        return Outcome(parse_mini_food(result), {"result": "ok", "cost_rub": 0})

    monkeypatch.setattr(mini_recognition, "polza", provider)

    def run_job():
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)

    run_job()
    rows = {d["items"][0]["name"]: d for d in client.send("drafts")}
    assert rows["Яичница"]["uncertainty"] == [
        "Недостаточно данных для точной оценки пищевой ценности. Количество масла оценено."
    ]
    assert not rows["Хлеб"]["uncertainty"]
    refs = [{"id": d["id"], "version": d["version"]} for d in rows.values()]
    anchor = rows["Чай"]
    client.send(
        "recognize",
        {
            "id": anchor["id"],
            "version": anchor["version"],
            "groups": refs,
            "text": "Хлеба 100 граммов, яичница без масла, ещё яблоко",
        },
    )
    run_job()
    after = {d["id"]: d for d in client.send("drafts")}
    assert after[rows["Хлеб"]["id"]]["items"][0]["amount"] == 100
    assert after[rows["Яичница"]["id"]]["items"][0]["name"] == "Яичница без масла"
    assert after[anchor["id"]]["items"] == anchor["items"]
    assert not after[anchor["id"]]["processing"]
    assert all(not d.get("error") for d in after.values())
    assert len(seen[-1]["review_candidates"]) == 3
    client.send(
        "food_review_save",
        {"groups": [{"id": d["id"], "version": d["version"]} for d in after.values()]},
    )
    assert {e["data"]["name"] for e in client.send("diary")["entries"] if e["kind"] == "food"} == {
        "Хлеб",
        "Яичница без масла",
        "Чай",
        "Яблоко",
    }


def test_new_food_cannot_silently_replace_existing_food(factory, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy import select
    from test_miniapp_stage2 import refs

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import parse_mini_food
    from nutrium.storage import Job
    from nutrium.worker import claim

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    c = Client(factory)
    c.enroll()
    names = ["Творог", "Сгущёнка", "Сухофрукты", "Яблоко"]
    response = []

    def provider(settings, category, payload, image=None):
        return Outcome(parse_mini_food({"candidates": response}), {"result": "ok", "cost_rub": 0})

    monkeypatch.setattr(mini_recognition, "polza", provider)

    def candidate(name, ref=None):
        return {
            "kind": "food",
            "foods": [{**FOOD, "name": name}],
            **({"candidate_ref": ref} if ref else {}),
        }

    def recognize(text, candidates, rows=None, anchor=None):
        response[:] = candidates
        data = {"text": text}
        if rows:
            data.update(refs(anchor or rows[0])[0], groups=refs(*rows))
        c.send("recognize", data)
        with factory() as db:
            job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
            owner, key = job.owner, job.id
        assert claim(factory, SETTINGS, key, owner) == "mini_food"
        mini_recognition.run(factory, SETTINGS, owner, key)
        return c.send("drafts")

    rows = recognize("Творог и сгущёнка", [candidate(n) for n in names[:2]])
    by_name = {d["items"][0]["name"]: d for d in rows}
    condensed = by_name["Сгущёнка"]
    # Reproduce the actual incorrect model reference from the complaint.
    rows = recognize("Сухофрукты 30г", [candidate("Сухофрукты", condensed["id"])], rows, condensed)
    assert {d["items"][0]["name"] for d in rows} == set(names[:3])
    condensed = next(d for d in rows if d["id"] == condensed["id"])
    rows = recognize("И ещё яблоко", [candidate("Яблоко", condensed["id"])], rows, condensed)
    assert {d["items"][0]["name"] for d in rows} == set(names)
    condensed = next(d for d in rows if d["id"] == condensed["id"])
    rows = recognize("Уточни количество", [candidate("Груша", condensed["id"])], rows, condensed)
    assert {d["items"][0]["name"] for d in rows} == set(names)
    condensed = next(d for d in rows if d["id"] == condensed["id"])
    assert "Добавить" in condensed["error"] and "заменить" in condensed["error"]
    rows = recognize(
        "Замени сгущёнку на грушу", [candidate("Груша", condensed["id"])], rows, condensed
    )
    expected = {"Творог", "Груша", "Сухофрукты", "Яблоко"}
    assert {d["items"][0]["name"] for d in rows} == expected
    assert len(rows) == 4
    assert all(not d.get("error") for d in rows)
    c.send("food_review_save", {"groups": refs(*rows)})
    assert {
        e["data"]["name"] for e in c.send("diary")["entries"] if e["kind"] == "food"
    } == expected


def test_model_review_saved_template_charges_without_diary_write(factory, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy import select

    from nutrium import mini_recognition
    from nutrium.integrations import Outcome
    from nutrium.recognition import parse_mini_food
    from nutrium.storage import Job, Record
    from nutrium.worker import claim

    monkeypatch.setattr(SETTINGS, "polza_key", SecretStr("mock-only"))
    client = Client(factory)
    client.enroll()
    client.send("recognize", {"text": "Каша"})
    monkeypatch.setattr(
        mini_recognition,
        "polza",
        lambda *args, **kwargs: Outcome(
            parse_mini_food(
                {"candidates": [{"kind": "food", "foods": [{**FOOD, "name": "Каша"}]}]}
            ),
            {"result": "ok", "cost_rub": 0},
        ),
    )
    with factory() as db:
        job = db.scalar(select(Job).where(Job.kind == "mini_food", Job.status == "ready"))
        owner, key = job.owner, job.id
    assert claim(factory, SETTINGS, key, owner) == "mini_food"
    mini_recognition.run(factory, SETTINGS, owner, key)
    draft = client.send("drafts")[0]
    meal = client.send(
        "meal_save",
        {"food": draft["items"][0], "review": [{"id": draft["id"], "version": draft["version"]}]},
    )
    assert client.send("drafts") == []
    assert client.send("diary")["total"]["kcal"] == 0
    with factory() as db:
        assert db.scalar(select(Record).where(Record.kind == "quota")).data["state"] == "charged"
    template = next(m for m in client.send("meals") if m["id"] == meal["id"])
    client.send("meal_log", {"id": template["id"], "version": template["version"]})
    old = next(e for e in client.send("diary")["entries"] if e["kind"] == "food")
    template = next(m for m in client.send("meals") if m["id"] == meal["id"])
    client.send(
        "meal_save",
        {
            "id": template["id"],
            "version": template["version"],
            "food": {**FOOD, "name": "Каша", "amount": 500},
        },
    )
    template = next(m for m in client.send("meals") if m["id"] == meal["id"])
    client.send(
        "meal_log",
        {"id": template["id"], "version": template["version"], "amount": 125},
    )
    client.send("meal_log", {"id": template["id"], "version": template["version"]})
    entries = [e for e in client.send("diary")["entries"] if e["kind"] == "food"]
    assert next(e for e in entries if e["id"] == old["id"]) == old
    assert sorted(e["data"]["amount"] for e in entries if e["id"] != old["id"]) == [125, 500]
    assert next(m for m in client.send("meals") if m["id"] == meal["id"])["food"]["amount"] == 500
