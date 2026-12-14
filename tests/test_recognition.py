import httpx

from nutrium.config import Settings
from nutrium.integrations import polza
from nutrium.recognition import Label, merge_label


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
