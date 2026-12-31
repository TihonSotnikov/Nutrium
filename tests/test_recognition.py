import httpx
import pytest

from nutrium.config import Settings
from nutrium.domain import RuleError
from nutrium.integrations import polza
from nutrium.recognition import Label, merge_label, parse_mini_food, recover_mini_label


@pytest.mark.parametrize(
    "updates,kcal,used",
    [
        ({"energy": 320, "energy_kj": 1345}, 320, None),
        ({"energy": 40, "energy_kj": 175}, 40, None),
        ({"energy": 0, "energy_kj": 0}, 0, None),
        ({"energy": 1319}, 320.5, "macros"),
        ({"energy": 905}, 905, None),
        ({"energy": 1319, "energy_kj": 5519}, 320.5, "macros"),
        ({"energy": 5180, "energy_unit": "kJ"}, 320.5, "macros"),
        ({"energy": 1319, "basis_unit": "ml"}, 1319, None),
        ({"energy": 125, "energy_kj": 532, "fat": 0, "carbs": 12}, 125, None),
        ({"energy": 1319, "energy_kj": 1337}, 319.550669216061, "kj"),
        ({"energy": 320, "energy_kj": 5337}, 320, None),
        ({"energy": 320, "energy_kj": 900}, 320, None),
        ({"energy": 1319, "carbs": None}, None, None),
        ({"energy": 1319, "carbs": 107}, None, None),
        ({"energy": 350, "energy_kj": 1337}, 350, None),
        ({"energy": 1319, "energy_kj": 1337, "carbs": None}, 319.550669216061, "kj"),
        ({"energy": 1319, "energy_kj": 1337, "carbs": 30}, 319.550669216061, "kj"),
        ({"energy": 1319, "energy_kj": 1337, "protein": 120}, 319.550669216061, "kj"),
        ({"energy": 1319, "energy_kj": 1337, "basis_unit": "ml"}, 1319, None),
        ({"energy": 1319, "energy_kj": 1337, "basis_unit": "serving"}, 1319, None),
        ({"energy": 1319, "energy_kj": 1337, "nutrition_source": "user"}, 1319, None),
        ({"energy": 1337, "energy_unit": "kJ"}, 319.550669216061, None),
        ({"energy": None, "energy_kj": 1337}, 319.550669216061, None),
    ],
)
def test_dual_unit_label_energy(updates, kcal, used):
    label = Label.model_validate(
        {
            "name": "Тестовые фрукты",
            "energy": 319,
            "basis_amount": 100,
            "basis_unit": "g",
            "protein": 2,
            "fat": 0.5,
            "carbs": 77,
            "nutrition_source": "label",
            **updates,
        }
    )
    result = recover_mini_label(label.pending())
    assert result["nutrition"]["kcal"] == (pytest.approx(kcal) if kcal is not None else None)
    assert (result.get("energy_conflict") or {}).get("used") == used
    assert ("kcal" in result["estimated_fields"]) == (used == "macros")


def test_only_explicit_mass_bounds_printed_energy_independent_of_macros():
    raw = {
        "name": "Тест",
        "energy": 1319,
        "energy_kj": 1337,
        "protein": 2,
        "fat": 0.5,
        "carbs": 77,
        "nutrition_source": "label",
    }
    assert recover_mini_label(Label(**raw).pending())["nutrition"]["kcal"] == 1319
    pending = Label(**raw, basis_amount=100, basis_unit="g").pending()
    assert recover_mini_label(pending, ["carbs"])["nutrition"]["kcal"] == pytest.approx(
        1337 / 4.184
    )


def test_unused_null_foods_preserves_label_but_does_not_hide_invalid_data():
    label = {
        "kind": "label",
        "label": {"name": "Каша", "energy": 128, "package_mass": 200},
        "foods": None,
        "estimated": True,
        "uncertainty": "photo_portion",
    }
    valid, invalid = parse_mini_food(
        {"candidates": [label, {**label, "label": {"name": "Сок", "energy": -10}}]}
    ).candidates
    assert valid.kind == "label" and valid.label.energy == 128
    assert valid.label.package_mass == 200 and valid.uncertainty == "photo_portion"
    assert invalid.kind == "clarify" and invalid.candidate_name == "Сок"


def test_bad_optional_kj_does_not_discard_label_or_other_food():
    result = parse_mini_food(
        {
            "candidates": [
                {
                    "kind": "label",
                    "label": {"name": "Йогурт", "energy": 80, "energy_kj": "нечитаемо"},
                },
                {"kind": "label", "label": {"name": "Сыр", "energy": 325, "energy_kj": 1350}},
            ]
        }
    )
    assert [item.label.energy for item in result.candidates] == [80, 325]


def test_stated_piece_count_uses_pieces_per_serving_and_never_uses_package_count():
    from nutrium.mini_recognition import apply_stated_portion

    raw = {
        "name": "Тестовые батончики",
        "energy": 142.8,
        "basis_amount": 1,
        "basis_unit": "serving",
        "serving_pieces": 2,
        "consumed_amount": 6,
        "consumed_unit": "serving",
    }
    result = parse_mini_food({"candidates": [{"kind": "label", "label": raw}]})
    revised = apply_stated_portion(result, "Шесть штук", {})
    (reading,) = revised.candidates
    pending = reading.label.pending()
    assert pending["amount"] == 3 and pending["count"] == 6 and pending["unit"] == "serving"
    untouched = apply_stated_portion(result, "В упаковке 6 штук", {})
    assert untouched == result
    reading.label.serving_pieces = None
    assert apply_stated_portion(revised, "6 штук", {}) == revised
    multi = result.model_copy(update={"candidates": [result.candidates[0], reading]})
    assert apply_stated_portion(multi, "6 штук", {}) == multi


def test_piece_portion_uses_its_own_serving_and_respects_weighed_amount():
    facts = {"name": "Роллы", "serving_mass": 120, "serving_pieces": 4}
    assert Label(**facts).pending()["amount"] is None
    assert Label(**facts, count=5).pending()["amount"] == 150
    weighed = Label(**facts, count=5, consumed_amount=145, consumed_unit="g").pending()
    assert weighed["amount"] == 145
    assert merge_label(Label(**facts, count=5), weighed)["amount"] == 145
    assert merge_label(Label(name="Роллы", count=3), weighed)["amount"] == 90
    portion = Label(name="Драже", count=7, serving_pieces=2, basis_unit="serving", basis_amount=1)
    assert portion.pending()["amount"] == 3.5
    drink = Label(name="Сок", count=3, serving_pieces=2, serving_volume=30, basis_unit="ml")
    assert drink.pending()["amount"] == 45


def test_count_refines_a_rounded_serving_fraction_before_unit_conversion():
    facts = {"name": "Сок", "count": 2, "serving_pieces": 3, "consumed_unit": "serving"}
    label = Label(**facts, consumed_amount=0.6667, serving_volume=90)
    assert label.pending()["amount"] == 60
    assert Label(**facts, consumed_amount=0.67).pending()["amount"] == 2 / 3
    assert Label(**facts, consumed_amount=0.75).pending()["amount"] == 0.75
    assert (
        Label(name="Сок", consumed_amount=0.6667, consumed_unit="serving").pending()["amount"]
        == 0.6667
    )


def test_piece_weight_fills_only_one_incomplete_label():
    from nutrium.mini_recognition import apply_stated_portion

    label = {"kind": "label", "label": {"name": "Печенье", "count": 3}}
    text = "Три печенья, одна штука весит 20 г"
    result = parse_mini_food({"candidates": [label]})
    filled = apply_stated_portion(result, text, {}).candidates[0].label.pending()
    assert filled["amount"] == 60 and filled["serving_mass"] == 20
    assert merge_label(Label(name="Печенье", count=4), filled)["amount"] == 80
    groups = {"correction_groups": [{"id": "a"}, {"id": "b"}]}
    assert apply_stated_portion(result, text, groups) is result
    partial = parse_mini_food(
        {
            "candidates": [
                {
                    "kind": "label",
                    "label": {**label["label"], "consumed_amount": 55, "consumed_unit": "g"},
                }
            ]
        }
    )
    assert apply_stated_portion(partial, text, {}) is partial


def test_legacy_dates_do_not_invalidate_a_readable_label():
    raw = {
        "kind": "label",
        "day": "yesterday!",
        "day_quote": 1,
        "label": {"name": "Каша", "energy": 80, "energy_kj": -1},
    }
    (candidate,) = parse_mini_food({"candidates": [raw]}).candidates
    assert candidate.label.energy == 80
    assert "day" not in candidate.model_dump()
    assert "day_quote" not in candidate.model_dump()


def test_piece_caption_joins_only_corroborating_columns_on_one_label():
    from nutrium.mini_recognition import apply_stated_portion

    facts = {
        "name": "Крекеры",
        "serving_mass": 30,
        "serving_pieces": 3,
        "count": 9,
        "nutrition_source": "label",
    }
    per_100 = dict(
        **facts,
        basis_amount=100,
        basis_unit="g",
        energy=400,
        protein=10,
        fat=12,
        carbs=63,
        consumed_amount=90,
        consumed_unit="g",
    )
    per_portion = dict(
        **facts,
        basis_amount=30,
        basis_unit="g",
        energy=120,
        protein=3,
        fat=3.6,
        carbs=18.9,
        consumed_amount=90,
        consumed_unit="g",
    )

    def read(*labels, photos=1, caption="9 шт."):
        response = parse_mini_food(
            {"candidates": [{"kind": "label", "label": entry} for entry in labels]}
        )
        return apply_stated_portion(response, caption, {}, initial_photos=photos).candidates

    for column in (
        per_portion,
        {
            **per_portion,
            "basis_amount": 3,
            "basis_unit": "serving",
            "consumed_amount": 3,
            "consumed_unit": "serving",
        },
    ):
        (single,) = read(column, per_100)
        assert single.label.pending()["amount"] == 90
        assert single.label.energy == 400
    assert len(read(per_100, per_100)) == 2
    assert len(read(per_100, per_portion, caption="Утром и вечером по 9 шт.")) == 2
    assert len(read(per_100, per_portion, photos=2)) == 2
    for change in (
        {"count": 3},
        {"energy": 110},
        {"protein": 5},
        {"serving_mass": 31},
        {"name": "Крекеры с сыром"},
        {"package_mass": 300},
        {"energy_kj": 2010},
        {"consumed_amount": 60},
    ):
        assert len(read(per_100, {**per_portion, **change})) == 2


def test_a_collective_package_count_is_not_per_product():
    from nutrium.mini_recognition import apply_stated_portion

    def labels(names):
        return parse_mini_food(
            {
                "candidates": [
                    {
                        "kind": "label",
                        "label": {
                            "name": name,
                            "package_mass": 125,
                            "packages_consumed": len(names),
                            "consumed_amount": len(names) * 125,
                            "consumed_unit": "g",
                        },
                    }
                    for name in names
                ]
            }
        )

    for names, caption in (
        (["Сыр", "Хлеб"], "Съела обе упаковки целиком."),
        (["Сыр", "Хлеб", "Орехи"], "Все три упаковки целиком"),
    ):
        result = labels(names)
        fixed = apply_stated_portion(result, caption, {}, initial_photos=1)
        assert [c.label.pending()["amount"] for c in fixed.candidates] == [125] * len(names)
        assert apply_stated_portion(result, caption, {}) is result
        for other in (
            "По две упаковки каждого",
            "Обе упаковки по половине",
            "Все четыре упаковки целиком",
        ):
            assert apply_stated_portion(result, other, {}, initial_photos=1) is result
    repeated = labels(["Сыр", "Сыр"])
    assert apply_stated_portion(repeated, "Обе упаковки целиком", {}, initial_photos=1) is repeated


def test_unique_scanned_identity_survives_swapped_model_references():
    from nutrium.mini_recognition import preserve_catalogue

    labels = [Label(name="Кефир", energy=52), Label(name="Молоко", energy=64)]
    response = parse_mini_food(
        {
            "candidates": [
                {
                    "kind": "label",
                    "catalogue_ref": 1 - i,
                    "label": {
                        "name": label.name,
                        "consumed_amount": (i + 1) * 100,
                        "consumed_unit": "g",
                    },
                }
                for i, label in enumerate(labels)
            ]
        }
    )
    cards = preserve_catalogue(response, labels).candidates
    assert [(c.label.name, c.label.energy, c.label.consumed_amount) for c in cards] == [
        ("Кефир", 52, 100),
        ("Молоко", 64, 200),
    ]


def test_label_merge_requires_identity_basis_and_consistent_values():
    yogurt = Label(name="Йогурт A", energy=80, protein=6).pending()
    assert merge_label(Label(name="Йогурт B", fat=1), yogurt)["nutrition"]["protein"] is None
    assert (
        merge_label(Label(name="Йогурт A", energy=99, fat=1), yogurt)["nutrition"]["protein"]
        is None
    )
    assert (
        merge_label(Label(name="Йогурт A", basis_unit="ml", fat=1), yogurt)["nutrition"]["protein"]
        is None
    )
    assert merge_label(Label(name="Йогурт A", fat=1), yogurt)["nutrition"]["protein"] == 6
    yogurt["nutrition"] = dict(sorted(yogurt["nutrition"].items()))
    updated = merge_label(Label(name="Йогурт A", energy=80, fat=1), yogurt)
    assert updated["nutrition"] == {"kcal": 80, "protein": 6, "fat": 1, "carbs": None}


def test_model_rejects_truncated_response_even_when_partial_json_is_valid():
    def respond(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": '{"candidates":[{"kind":"food","foods":[]}]}'},
                    }
                ]
            },
        )

    result = polza(
        Settings(polza_key="synthetic"),
        "mini_food",
        {"text": "яблоко"},
        transport=httpx.MockTransport(respond),
    )
    assert result.value is None
    assert result.metrics["result"] == "output_limit"
    assert not result.retry


def test_core_import_does_not_load_telegram():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import nutrium.application, nutrium.recognition, nutrium.analytics, "
                "nutrium.scheduling; assert 'aiogram' not in sys.modules; "
                "assert 'nutrium.telegram_identity' not in sys.modules"
            ),
        ],
        check=True,
    )


@pytest.mark.parametrize(("unit", "dimension"), [("g", "package_mass"), ("ml", "package_volume")])
def test_initial_measured_portion_wins_over_package_share_but_allows_edits(unit, dimension):
    from nutrium.mini_recognition import apply_stated_portion, initial_portion

    facts = dict(name="Десерт", basis_unit=unit, protein=10, **{dimension: 180})
    weighed = dict(**facts, consumed_amount=39, consumed_unit=unit, count=3, packages_consumed=0.25)
    result = parse_mini_food(
        {
            "candidates": [
                {"kind": "label", "label": weighed},
                {"kind": "label", "label": {**facts, "name": "Крем", "packages_consumed": 0.5}},
                {
                    "kind": "label",
                    "label": {**weighed, "target_nutrient": "protein", "target_amount": 7},
                },
            ]
        }
    )
    first, other, target = [initial_portion(c).label.pending() for c in result.candidates]
    assert (first["amount"], first["unit"], first["count"]) == (39, unit, 3)
    assert other["amount"] == 90 and target["amount"] == 70
    assert merge_label(Label(**facts, packages_consumed=0.5), first)["amount"] == 90
    single = parse_mini_food({"candidates": [{"kind": "label", "label": weighed}]})
    fraction = apply_stated_portion(single, "1/3", {})
    assert initial_portion(fraction.candidates[0]).label.pending()["amount"] == 60


def test_followup_completes_unresolved_portion_and_respects_new_amount():
    half = Label(name="Йогурт", packages_consumed=0.5).pending()
    assert merge_label(Label(name="Йогурт", package_mass=180), half)["amount"] == 90
    assert merge_label(Label(name="Йогурт", package_volume=200), half)["unit"] == "ml"
    target = Label(name="Сыр", target_nutrient="protein", target_amount=20).pending()
    assert merge_label(Label(name="Сыр", protein=25), target)["amount"] == 80
    revised = merge_label(
        Label(name="Сыр", protein=25, consumed_amount=40, consumed_unit="g"), target
    )
    assert revised["amount"] == 40 and revised["target_nutrient"] is None
    changed = merge_label(Label(name="Йогурт", package_mass=180, packages_consumed=1), half)
    assert changed["amount"] == 180
    # A resolved, manually edited portion must not revert on a later update.
    edited = {**changed, "amount": 60}
    assert merge_label(Label(name="Йогурт", protein=4), edited)["amount"] == 60
    assert merge_label(Label(name="Молоко", package_mass=180), half)["amount"] is None


def test_new_fraction_cannot_silently_reuse_a_previous_amount_or_count():
    old = Label(name="Галеты", consumed_amount=50, consumed_unit="g", count=2).pending()
    half = Label(name="Галеты", packages_consumed=0.5)
    pending = merge_label(half, old)
    assert pending["amount"] is None and pending["count"] is None
    assert merge_label(Label(name="Галеты", package_mass=180), pending)["amount"] == 90
    assert merge_label(half, {**old, "package_mass": 260})["amount"] == 130


@pytest.mark.parametrize("scope", ["serving", "package"])
def test_density_uses_only_corresponding_dimensions_across_corrections(scope):
    earlier = Label(name="Десерт", **{f"{scope}_mass": 120}).pending()
    extra = Label(name="Десерт", **{f"{scope}_volume": 100})
    assert merge_label(extra, earlier)["density"] == 1.2
    measured = merge_label(extra, {**earlier, "density": 1.1})
    assert measured["density"] == 1.1
    estimate = merge_label(extra, {**earlier, "density": 1.1, "density_estimated": True})
    assert estimate["density"] == 1.2 and not estimate["density_estimated"]
    other = "package" if scope == "serving" else "serving"
    unrelated = Label(name="Десерт", **{f"{other}_volume": 500})
    assert merge_label(unrelated, earlier)["density"] is None


def test_distinct_serving_sizes_cannot_share_a_nutrition_column():
    old = Label(name="Сыр", basis_unit="serving", basis_amount=1, serving_mass=50, energy=110)
    new = Label(name="Сыр", basis_unit="serving", basis_amount=1, serving_mass=100, protein=8)
    assert merge_label(new, old.pending())["nutrition"]["kcal"] is None
    same = new.model_copy(update={"serving_mass": 50})
    assert merge_label(same, old.pending())["nutrition"]["kcal"] == 110


def test_mixed_model_group_keeps_each_failed_food_under_its_own_name():
    from nutrium.recognition import parse_mini_food

    rice = {
        "name": "Рис",
        "amount": 150,
        "unit": "g",
        "basis_amount": 100,
        "basis_unit": "g",
        "basis": {"kcal": 130, "protein": 3, "fat": 0.3, "carbs": 28},
    }
    foods = [rice, {**rice, "name": "Сыр", "amount": None}, {"name": "Кефир"}]
    result = parse_mini_food({"candidates": [{"kind": "food", "foods": foods}]})
    assert [f.name for c in result.candidates for f in c.foods] == ["Рис"]
    assert [c.candidate_name for c in result.candidates if c.kind == "clarify"] == ["Сыр", "Кефир"]

    for metadata in ({"day": "yesterday!"}, {"unexpected": True}):
        recovered = parse_mini_food({"candidates": [{"kind": "food", "foods": [rice], **metadata}]})
        (only,) = recovered.candidates
        assert only.kind == "food" and only.foods[0].name == "Рис"


def test_voice_diagnostics_distinguish_http_transport_and_bad_transcripts():
    from nutrium.integrations import transcribe

    def send(response):
        def respond(request):
            if isinstance(response, Exception):
                raise response
            return response

        result = transcribe(
            Settings(polza_key="private-key"),
            b"OggSprivate-audio",
            transport=httpx.MockTransport(respond),
        )
        assert "private" not in repr(result.metrics)
        assert not result.retry
        return result

    billed = send(httpx.Response(402, json={"error": "private", "usage": {"cost_rub": 0.02}}))
    assert billed.value is None and billed.metrics["cost_rub"] == 0.02
    assert billed.metrics["http_status"] == 402 and billed.metrics["failure_reason"] == "http_error"
    assert send(httpx.Response(503, text="private")).metrics["failure_reason"] == "http_error"
    assert send(httpx.ReadTimeout("private")).metrics["failure_reason"] == "timeout"
    assert send(httpx.ConnectError("private")).metrics["failure_reason"] == "connection"
    for data in ([], {"text": " "}, {"text": "x" * 2401}):
        bad = send(httpx.Response(200, json=data))
        assert bad.metrics["failure_reason"] == "invalid_response" and bad.value is None
    good = send(httpx.Response(200, json={"text": " private ", "usage": {"cost_rub": True}}))
    assert good.value == "private" and good.metrics["cost_rub"] is None
    assert good.metrics["http_status"] == 200 and "failure_reason" not in good.metrics


def test_fraction_caption_requires_one_package_and_no_other_instruction():
    from nutrium.mini_recognition import apply_stated_portion
    from nutrium.recognition import parse_mini_food

    milk = {"kind": "label", "label": {"name": "Молоко", "package_volume": 900, "basis_unit": "ml"}}
    single = parse_mini_food({"candidates": [milk]})
    for text in ("1/0", "0/4", "1/4 литра", "2/1", "1/4 порции", "1/4 и 2 яблока"):
        assert apply_stated_portion(single, text, {}) is single
    for candidates in ([milk, milk], [{"kind": "label", "label": {"name": "Сок"}}]):
        result = parse_mini_food({"candidates": candidates})
        assert apply_stated_portion(result, "1/4", {}) is result
    result = apply_stated_portion(single, "1/3", {})
    assert result.candidates[0].label.pending()["amount"] == 300
    previous = Label(**milk["label"], consumed_amount=120, consumed_unit="ml").pending()
    review = {"correction_groups": [{"pending_label": previous}]}
    result = apply_stated_portion(single, "1/3", review)
    assert result.candidates[0].label.pending()["amount"] == 40
    new = parse_mini_food({"candidates": [{**milk, "candidate_ref": "new"}]})
    with pytest.raises(RuleError):
        apply_stated_portion(new, "1/3", review)


def test_stated_count_uses_existing_serving_dimension_on_followup():
    from nutrium.mini_recognition import apply_stated_portion

    prior = Label(name="Печенье", serving_mass=30, serving_pieces=3).pending()
    reply = parse_mini_food({"candidates": [{"kind": "label", "label": {"name": "Печенье"}}]})
    item = apply_stated_portion(reply, "12 шт.", {"label_source": prior}).candidates[0]
    assert item.label.pending()["amount"] == 120
    assert item.label.count == 12
    weighed = {**prior, "amount": 117, "unit": "g", "count": 12}
    review = {"correction_groups": [{"pending_label": weighed}]}
    same = apply_stated_portion(reply, "12 шт.", review).candidates[0].label
    assert merge_label(same, weighed)["amount"] == 117
    changed = apply_stated_portion(reply, "6 шт.", review).candidates[0].label
    assert merge_label(changed, weighed)["amount"] == 60
    unrelated = {**prior, "name": "Крекеры"}
    assert apply_stated_portion(reply, "12 шт.", {"label_source": unrelated}) is reply


def test_catalogue_refinement_may_add_but_not_erase_readings():
    from nutrium.mini_recognition import preserves_readings

    raw = {
        "name": "Молоко",
        "energy": 59,
        "energy_kj": 247,
        "protein": 3,
        "basis_unit": "ml",
        "basis_amount": 100,
        "nutrition_source": "label",
    }

    def response(*entries):
        return parse_mini_food(
            {"candidates": [{"kind": "label", "label": item} for item in entries]}
        )

    supplemented = {**raw, "package_volume": 900, "fat": 3.2}
    assert preserves_readings(response(raw), response(supplemented))
    assert not preserves_readings(response(raw, raw), response(supplemented))
    for changes in (
        {"energy_kj": None},
        {"energy_unit": "kJ"},
        {"name": "Кефир"},
        {"basis_unit": "g"},
        {"nutrition_source": "catalogue"},
        {"protein": 4},
    ):
        assert not preserves_readings(response(raw), response({**raw, **changes}))


def test_longer_catalogue_name_requires_a_unique_matching_package_and_column():
    from nutrium.mini_recognition import preserve_catalogue

    raw = {
        "name": "Сок яблочный",
        "energy": 45,
        "protein": 0.1,
        "fat": 0,
        "carbs": 11,
        "basis_unit": "ml",
        "basis_amount": 100,
        "package_volume": 500,
        "nutrition_source": "label",
    }
    item = {"kind": "label", "label": raw}

    def merge(items, *variants):
        records = [
            Label(
                **{
                    **raw,
                    "name": "Сок яблочный осветлённый",
                    "nutrition_source": "catalogue",
                    **change,
                }
            )
            for change in variants
        ]
        return preserve_catalogue(parse_mini_food({"candidates": items}), records).candidates

    assert len(merge([item], {})) == 1
    assert len(merge([item], {"name": raw["name"], "package_volume": 1000})) == 2
    assert len(merge([{**item, "catalogue_ref": 0}], {"package_volume": 1000})) == 2
    assert len(merge([item, item], {})) == 2  # Separate candidate rows are never collapsed.
    for change in (
        {"package_volume": 1000},
        {"carbs": 10},
        {"name": "Сок виноградный"},
        {"basis_unit": "g"},
        {"fat": None},
    ):
        assert len(merge([item], change)) == 2
    assert len(merge([item], {}, {"name": "Сок яблочный с мякотью"})) == 3
    assert len(merge([{**item, "estimated_fields": ["protein"]}], {})) == 2


def test_food_photos_retain_detail_and_fall_back_as_a_batch(monkeypatch):
    import base64
    from io import BytesIO

    from PIL import Image

    from nutrium import integrations
    from nutrium.mini_recognition import food_photos
    from nutrium.mini_service import media_image

    def photo(width):
        stream = BytesIO()
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "private description"
        Image.new("RGB", (width, width // 4), "orange").save(stream, "JPEG", exif=exif)
        return base64.b64encode(stream.getvalue()).decode()

    photos = [photo(4096), photo(2400), photo(400)]
    detailed = food_photos(photos)
    for entry, edge in zip(detailed, (4032, 2400, 400), strict=True):
        with Image.open(BytesIO(base64.b64decode(entry["image"]))) as image:
            assert image.size == (edge // 4, edge)
            assert image.format == "JPEG" and not image.getexif()
    compact = [media_image(source) for source in photos]
    assert compact[0] != detailed[0] and compact[2] == detailed[2]
    limit = sum(len(base64.b64decode(entry["image"])) for entry in compact)
    monkeypatch.setattr(integrations, "PHOTO_BATCH_BYTES", limit)
    assert food_photos(photos) == compact
    monkeypatch.setattr(integrations, "PHOTO_BATCH_BYTES", limit - 1)
    with pytest.raises(RuleError, match="Общий размер"):
        food_photos(photos)


def test_mixed_input_keeps_the_same_schema_and_adds_edit_guidance_only_in_review():
    import json

    from nutrium.integrations import PACKAGE_FORMAT, PHOTO_GUIDANCE, REVIEW
    from nutrium.providers import MODEL, PHOTO_MODEL

    extra = "\n" + PACKAGE_FORMAT + "\n"
    systems = []

    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == (PHOTO_MODEL if image else MODEL)
        assert body.get("reasoning_effort") == ("low" if image else None)
        assert body["max_tokens" if image else "max_completion_tokens"] == 6144
        system, user = body["messages"]
        systems.append(system["content"])
        text, *photos = user["content"]
        assert json.loads(text["text"]) == payload
        assert [p["type"] for p in photos] == (["image_url"] if image else [])
        raw = {"candidates": [{"kind": "label", "label": {"name": "Каша", "energy": 85}}]}
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(raw)}}]},
        )

    for image, context in (
        (b"photo", {}),
        (b"photo", {"pending_label": {"name": "Каша"}}),
        (b"photo", {"review_candidates": [{"id": "a"}]}),
        (None, {}),
    ):
        payload = {"text": "Каша 200 г и продукт на фото", "previous": [], **context}
        result = polza(
            Settings(polza_key="synthetic"),
            "mini_food",
            payload,
            image=image,
            transport=httpx.MockTransport(respond),
        )
        assert result.value.candidates[0].label.energy == 85
        assert (REVIEW in systems[-1]) == bool(context)
        assert "catalogue" not in systems[-1] and "visible_barcodes" not in systems[-1]
        assert (PHOTO_GUIDANCE in systems[-1]) == bool(image and not context)
        assert systems[-1].endswith(extra) == bool(image)
        schema = systems[-1].removesuffix(extra).removesuffix(PHOTO_GUIDANCE).split("\nSchema: ")[1]
        assert "barcode_only" in json.loads(schema)["properties"]
    assert systems[0] == systems[3] + PHOTO_GUIDANCE + extra
    assert systems[1] == systems[2]


def test_group_review_fits_25_labels_without_losing_evidence_or_zeroes():
    import json

    from nutrium.integrations import INPUT_LIMIT
    from nutrium.mini_recognition import review_evidence

    labels = [
        Label(
            name=f"Тестовый продукт {n}",
            energy=50,
            protein=3,
            fat=0,
            carbs=9,
            basis_amount=100,
            basis_unit="g",
            package_mass=250,
            packages_consumed=0.5,
            nutrition_source="label",
        ).pending()
        for n in range(25)
    ]
    groups = [
        review_evidence(
            {
                "id": f"{n:032d}",
                "day": "private-day",
                "version": 3,
                "pending_label": label,
                "items": [{"name": label["name"], "actual": label["nutrition"]}],
            }
        )
        for n, label in enumerate(labels)
    ]
    assert len({group["id"] for group in groups}) == 25
    for group, label in zip(groups, labels, strict=True):
        assert set(group) == {"id", "pending_label"}
        evidence = group["pending_label"]
        assert evidence["nutrition"] == label["nutrition"]
        assert evidence["amount"] == 125 and evidence["package_mass"] == 250
    payload = {
        "text": "Первого продукта 80 г",
        "source_text": "По половине упаковки каждого",
        "review_candidates": groups,
    }
    assert len(json.dumps(payload, ensure_ascii=False)) < INPUT_LIMIT

    incomplete = {**labels[0], "nutrition": {**labels[0]["nutrition"], "fat": None}}
    group = review_evidence(
        {"id": "one", "pending_label": incomplete, "question": "Сколько жиров?"}
    )
    assert group["pending_label"]["nutrition"]["fat"] is None
    assert group["question"] == "Сколько жиров?"


def test_catalogue_refinement_preserves_each_ordinary_row():
    from nutrium.mini_recognition import preserves_readings

    tea = {
        "name": "Чай",
        "amount": 150,
        "unit": "ml",
        "basis_amount": 100,
        "basis_unit": "ml",
        "basis": {"kcal": 0, "protein": 0, "fat": 0, "carbs": 0},
    }
    product = {"kind": "label", "label": {"name": "Сыр", "nutrition_source": "catalogue"}}

    def response(foods):
        return parse_mini_food({"candidates": [product, {"kind": "food", "foods": foods}]})

    first = response([tea, tea])
    assert not preserves_readings(first, response([tea]))
    assert not preserves_readings(first, response([tea, {**tea, "name": "Сок"}]))
    assert preserves_readings(first, response([tea, tea]))
    estimate = {"kind": "label", "label": {"name": "Хлеб", "nutrition_source": "estimate"}}
    mixed = parse_mini_food({"candidates": [product, estimate]})
    assert not preserves_readings(mixed, response([tea]))
    unnamed = {
        "kind": "label",
        "label": {"name": "Нет названия", "nutrition_source": "label", "energy": 85},
    }
    identified = {"kind": "label", "label": {**unnamed["label"], "name": "Ряженка"}}
    assert preserves_readings(
        parse_mini_food({"candidates": [unnamed]}), parse_mini_food({"candidates": [identified]})
    )


def test_sideways_detail_rotates_small_print_and_skips_upright_text():
    from io import BytesIO
    from random import Random

    from PIL import Image, ImageDraw

    from nutrium.photo_detail import sideways_detail

    # Variable-width strokes form left-aligned lines without platform fonts.
    tag = Image.new("L", (360, 480), 240)
    draw = ImageDraw.Draw(tag)
    rng = Random(32)
    for i in range(28):
        x, y = 24, 28 + i * 14
        while x < (315, 290, 300, 120)[i % 4]:
            draw.rectangle((x, y, x + rng.randint(0, 2), y + 7), fill=45)
            x += rng.randint(3, 8)
    for angle in (0, 90, -90):
        photo = Image.new("L", (1080, 1440), 65)
        photo.paste(tag.rotate(angle, expand=True), (190, 370))
        buf = BytesIO()
        photo.save(buf, "JPEG", quality=88)
        detail = sideways_detail(buf.getvalue())
        if not angle:
            assert detail is None
            continue
        with Image.open(BytesIO(detail)) as enlarged:
            assert enlarged.height > enlarged.width > tag.width
            halves = enlarged.resize((2, 1), Image.Resampling.BOX)
            assert halves.getpixel((0, 0)) < halves.getpixel((1, 0))


def test_photo_detail_shares_one_request_and_never_displaces_an_original(monkeypatch):
    from nutrium import integrations

    monkeypatch.setattr(
        integrations, "sideways_detail", lambda raw: b"zoom" if raw == b"b" else None
    )
    originals = (b"a", b"b", b"b")
    images, guide = integrations.photo_request(originals, False, "")
    assert images == (*originals, b"zoom")
    assert "Image 4 magnifies small text in image 2" in guide
    assert integrations.photo_request(originals, True, "Измени вес")[0] == originals
    images, guide = integrations.photo_request(originals, True, "Перепроверь КБЖУ по фото")
    assert images == (*originals, b"zoom") and integrations.REREAD_GUIDANCE in guide
    full = (b"b",) * 8
    assert integrations.photo_request(full, False, "")[0] == full
    monkeypatch.setattr(integrations, "PHOTO_BATCH_BYTES", 6)
    assert integrations.photo_request(originals, False, "")[0] == originals


def test_label_reread_requires_explicit_intent_without_new_numbers():
    from nutrium.recognition import requests_label_reread

    assert requests_label_reread("Перечитай этикетку, пожалуйста")
    assert requests_label_reread("Проверьте калорийность по фото")
    for text in (
        "Пересчитай КБЖУ",
        "Не проверяй этикетку",
        "Проверь вес по этикетке",
        "Проверь КБЖУ, там 214 ккал",
    ):
        assert not requests_label_reread(text)
