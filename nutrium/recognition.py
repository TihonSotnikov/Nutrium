"""Food recognition candidates and draft updates."""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from pydantic import Field, model_validator

from nutrium.application import AmbiguousDay
from nutrium.domain import METRICS, FlatFood, Food, Nutrition, RuleError, StrictModel, Unit
from nutrium.storage import Draft


def resolve_label_portion(pending):
    """Resolve portion intent only after the independent nutrition basis is known."""
    result = dict(pending)
    target = result.get("target_nutrient")
    if target and result.get("target_amount"):
        value = result["nutrition"].get(target)
        result["amount"] = (
            result["target_amount"] * result["basis_amount"] / value
            if value and value > 0
            else None
        )
        result["unit"] = result["basis_unit"]
    elif result.get("packages_consumed") is not None:
        count = result["packages_consumed"]
        mass, volume = result.get("package_mass"), result.get("package_volume")
        if mass and (result["basis_unit"] == "g" or not volume):
            result.update(amount=count * mass, unit="g")
        elif volume:
            result.update(amount=count * volume, unit="ml")
    return result


class Label(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    energy: float | None = Field(default=None, ge=0, le=1_000_000)
    energy_unit: Literal["kcal", "kJ"] = "kcal"
    protein: float | None = Field(default=None, ge=0, le=1_000_000)
    fat: float | None = Field(default=None, ge=0, le=1_000_000)
    carbs: float | None = Field(default=None, ge=0, le=1_000_000)
    basis_amount: float = Field(default=100, gt=0, le=100_000)
    basis_unit: Unit = "g"
    serving_mass: float | None = Field(default=None, gt=0, le=100_000)
    serving_volume: float | None = Field(default=None, gt=0, le=100_000)
    density: float | None = Field(default=None, gt=0, le=1000)
    density_estimated: bool = False
    # Package dimensions describe the container, not the nutrition column.
    package_mass: float | None = Field(default=None, gt=0, le=100_000)
    package_volume: float | None = Field(default=None, gt=0, le=100_000)
    packages_consumed: float | None = Field(default=None, gt=0, le=1000)
    nutrition_source: Literal["user", "label", "catalogue", "estimate"] | None = None
    count: int | None = Field(default=None, gt=0, le=1000)
    consumed_amount: float | None = Field(default=None, gt=0, le=100_000)
    consumed_unit: Unit | None = None
    target_nutrient: Literal["kcal", "protein", "fat", "carbs"] | None = None
    target_amount: float | None = Field(default=None, gt=0, le=100_000)

    def pending(self):
        amount = self.basis_amount
        unit = self.basis_unit
        consumed, consumed_unit = self.consumed_amount, self.consumed_unit
        density = self.density
        if self.package_mass and self.package_volume:
            density = self.package_mass / self.package_volume
        if unit == "serving" and self.serving_volume and not self.serving_mass:
            amount, unit = amount * self.serving_volume, "ml"
        if consumed_unit == "serving" and self.serving_volume and not self.serving_mass:
            consumed, consumed_unit = (consumed * self.serving_volume if consumed else None), "ml"
        return resolve_label_portion(
            {
                "name": self.name,
                "basis_amount": amount,
                "basis_unit": unit,
                "amount": consumed,
                "count": self.count,
                "unit": consumed_unit,
                "serving_mass": self.serving_mass,
                "serving_volume": self.serving_volume,
                "density": density,
                "density_estimated": self.density_estimated
                and not (self.package_mass and self.package_volume),
                "package_mass": self.package_mass,
                "package_volume": self.package_volume,
                "packages_consumed": self.packages_consumed,
                "target_nutrient": self.target_nutrient,
                "target_amount": self.target_amount,
                "nutrition_source": self.nutrition_source,
                "nutrition": {
                    "kcal": (
                        self.energy / (4.184 if self.energy_unit == "kJ" else 1)
                        if self.energy is not None
                        else None
                    ),
                    "protein": self.protein,
                    "fat": self.fat,
                    "carbs": self.carbs,
                },
            }
        )


FOOD_QUESTIONS = {
    "food": "Что это за блюдо или продукт?",
    "ingredients": "Уточните состав блюда.",
    "portion": "Сколько вы съели? Напишите вес или размер порции.",
    "label": "Пришлите фото таблицы пищевой ценности.",
    "count": "Сколько штук было в порции?",
}


FOOD_UNCERTAINTY = {
    "photo_portion": "вес оценён по фото",
    "portion": "размер порции оценён",
    "ingredients": "состав известен не полностью",
    "preparation": "способ приготовления оценён",
}
FOOD_INPUT_HINT = "Опишите еду или пришлите фото. Другие действия доступны в меню."


class FoodCandidate(StrictModel):
    kind: Literal["food", "clarify", "label", "unsupported", "information", "ambiguous", "reply"]
    foods: list[Food] = Field(default_factory=list, max_length=15)
    answer: str | None = Field(default=None, max_length=480)
    estimated: bool = False
    uncertainty: Literal["photo_portion", "portion", "ingredients", "preparation"] | None = None
    day: str | None = Field(default=None, pattern=r"^(yesterday|[0-9]{4}-[0-9]{2}-[0-9]{2})$")
    label: Label | None = None
    clarification: Literal["food", "ingredients", "portion", "label", "count"] | None = None

    @model_validator(mode="after")
    def require_candidate_fields(self):
        if (
            self.kind in ("food", "information")
            and not self.foods
            or self.foods
            and self.kind not in ("food", "clarify", "information")
            or (self.kind == "label") != (self.label is not None)
            or (self.kind == "clarify") != (self.clarification is not None)
            or self.kind == "reply"
            and not self.answer
        ):
            raise ValueError(f"Invalid fields for {self.kind} candidate")
        if self.day and self.day != "yesterday":
            date.fromisoformat(self.day)
        return self


class FoodRecognition(StrictModel):
    candidates: list[FoodCandidate] = Field(min_length=1, max_length=5)
    uncertainty_comment: str | None = Field(default=None, max_length=320)

    @model_validator(mode="after")
    def reply_is_standalone(self):
        if len(self.candidates) != 1 and any(item.kind == "reply" for item in self.candidates):
            raise ValueError("A standalone reply must be the sole candidate")
        return self


class NutrientCorrection(StrictModel):
    value: float = Field(ge=0, le=1_000_000)
    quote: str = Field(min_length=1, max_length=320)


class NutritionCorrection(StrictModel):
    basis_amount: float = Field(gt=0, le=100_000)
    basis_unit: Unit
    basis_quote: str = Field(min_length=1, max_length=320)
    fields: dict[Literal["kcal", "protein", "fat", "carbs"], NutrientCorrection] = Field(
        min_length=1, max_length=4
    )


class MiniFoodCandidate(FoodCandidate):
    kind: Literal["food", "clarify", "label", "unsupported", "ambiguous"]
    foods: list[FlatFood] = Field(default_factory=list, max_length=15)
    candidate_name: str | None = Field(default=None, max_length=120)
    candidate_ref: str | None = Field(default=None, max_length=32)
    uncertainty_note: str | None = Field(default=None, max_length=320)
    catalogue_ref: int | None = Field(default=None, ge=0, le=7)
    nutrition_correction: NutritionCorrection | None = None
    estimated_fields: list[Literal["kcal", "protein", "fat", "carbs"]] = Field(
        default_factory=list, max_length=4
    )


class MiniFoodRecognition(FoodRecognition):
    candidates: list[MiniFoodCandidate] = Field(min_length=1, max_length=25)
    visible_barcodes: list[str] = Field(default_factory=list, max_length=8)
    barcode_only: bool = False


def parse_mini_food(raw):
    """Validate each candidate and each food independently inside bounded JSON."""
    from pydantic import ValidationError

    if not isinstance(raw, dict) or set(raw) - {
        "candidates",
        "uncertainty_comment",
        "visible_barcodes",
        "barcode_only",
    }:
        return MiniFoodRecognition.model_validate(raw)
    candidates = raw.get("candidates")
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 25:
        return MiniFoodRecognition.model_validate(raw)
    valid = []
    for candidate in candidates:
        if (
            isinstance(candidate, dict)
            and candidate.get("kind") == "label"
            and isinstance(candidate.get("label"), dict)
        ):
            raw_label = candidate["label"]
            if not isinstance(raw_label.get("name"), str) or not raw_label["name"].strip():
                candidate = {**candidate, "label": {**raw_label, "name": "Нет названия"}}
        try:
            valid.append(MiniFoodCandidate.model_validate(candidate))
            continue
        except ValidationError:
            pass
        if not isinstance(candidate, dict) or candidate.get("kind") not in (
            "food",
            "clarify",
            "label",
        ):
            # Never turn arbitrary non-food output into an invented food.
            continue
        foods = candidate.get("foods", [])
        if not isinstance(foods, list) or len(foods) > 15:
            foods = []
        accepted = []
        for food in foods:
            try:
                accepted.append(FlatFood.model_validate(food))
            except ValidationError:
                continue
        name = candidate.get("candidate_name")
        if not isinstance(name, str) or not name.strip():
            name = next(
                (
                    f.get("name")
                    for f in foods
                    if isinstance(f, dict) and isinstance(f.get("name"), str)
                ),
                None,
            )
        hint = name[:120] if isinstance(name, str) else None
        day = candidate.get("day")
        invalid_day = False
        if day is not None and day != "yesterday":
            try:
                date.fromisoformat(day)
            except (TypeError, ValueError):
                invalid_day, day = True, None
        if accepted:
            item = MiniFoodCandidate(kind="food", foods=accepted, day=day)
            if invalid_day:
                item = item.model_copy(update={"day": "invalid"})
            valid.append(item)
        # Invalid required fields need repair, not a guessed nutrition value.
        valid.append(
            MiniFoodCandidate(kind="clarify", clarification="food", candidate_name=hint, day=day)
        )
    if not valid:
        return MiniFoodRecognition.model_validate(raw)
    # Construct only after individual strict validation. The provider limit is
    # five raw candidates; splitting a partially valid group can create up to ten.
    comment = raw.get("uncertainty_comment")
    if not isinstance(comment, str) or len(comment) > 320:
        comment = None
    codes = raw.get("visible_barcodes", [])
    codes = (
        [code for code in codes[:8] if isinstance(code, str) and re.fullmatch(r"[0-9]{8,14}", code)]
        if isinstance(codes, list)
        else []
    )
    return MiniFoodRecognition.model_construct(
        candidates=valid,
        uncertainty_comment=comment,
        visible_barcodes=codes,
        barcode_only=raw.get("barcode_only") is True,
    )


def label_identity(name):
    return " ".join(re.findall(r"\w+", name.casefold().replace("ё", "е")))


def compatible_labels(previous, new):
    return (
        (
            previous.get("missing_name")
            or label_identity(previous["name"]) == label_identity(new["name"])
        )
        and (previous["basis_amount"], previous["basis_unit"])
        == (new["basis_amount"], new["basis_unit"])
        and all(
            old is None or current is None or abs(old - current) <= max(0.1, 0.01 * old)
            for old, current in (
                (previous["nutrition"][key], new["nutrition"][key]) for key in METRICS
            )
        )
    )


def merge_label(label, previous):
    new = label.pending()
    if not previous or not compatible_labels(previous, new):
        return new
    combined = {
        k: previous["nutrition"].get(k)
        if previous["nutrition"].get(k) is not None
        else new["nutrition"].get(k)
        for k in METRICS
    }
    return resolve_label_portion(
        {
            **new,
            "nutrition": combined,
            "amount": new.get("amount") or previous.get("amount"),
            "unit": new.get("unit") or previous.get("unit"),
            "serving_mass": new.get("serving_mass") or previous.get("serving_mass"),
            "serving_volume": new.get("serving_volume") or previous.get("serving_volume"),
            "density": new.get("density") or previous.get("density"),
            "density_estimated": new.get("density_estimated")
            if new.get("density")
            else previous.get("density_estimated", False),
            "package_mass": new.get("package_mass") or previous.get("package_mass"),
            "package_volume": new.get("package_volume") or previous.get("package_volume"),
            "nutrition_source": previous.get("nutrition_source") or new.get("nutrition_source"),
            "count": new.get("count") or previous.get("count"),
            **(
                {"estimated_fields": previous["estimated_fields"]}
                if previous.get("estimated_fields")
                else {}
            ),
        }
    )


def missing_label_name(name):
    return label_identity(name) in {"нет названия", "продукт с этикетки", "продукт по штрихкоду"}


def recover_mini_label(pending, estimated=()):
    """One missing nutrient on a shared label basis may be estimated, never asserted as fact."""
    values = dict(pending["nutrition"])
    missing = [key for key, value in values.items() if value is None]
    estimated = set(estimated) | set(pending.get("estimated_fields", ()))
    if len(missing) == 1:
        key = missing[0]
        factors = {"protein": 4, "fat": 9, "carbs": 4}
        known_energy = sum(
            values[k] * factor for k, factor in factors.items() if values[k] is not None
        )
        inferred = known_energy if key == "kcal" else (values["kcal"] - known_energy) / factors[key]
        candidate = {**values, key: inferred}
        mass = (
            pending["basis_amount"]
            if pending["basis_unit"] == "g"
            else (
                pending["basis_amount"] * pending["serving_mass"]
                if pending["basis_unit"] == "serving" and pending.get("serving_mass")
                else None
            )
        )
        if 0 <= inferred <= 1_000_000 and (
            mass is None or sum(candidate[k] for k in factors) <= mass
        ):
            values = candidate
            estimated.add(key)
    return resolve_label_portion(
        {
            **pending,
            "nutrition": values,
            "estimated_fields": sorted(estimated),
            "missing_name": missing_label_name(pending["name"]),
        }
    )


def explicitly_corrected_label(previous, new, text):
    """Permit only a uniquely stated numerical correction on the same label basis.

    Model output alone never authorizes a change to previously known nutrients.
    Other formulations can still be corrected in the manual editor.
    """
    text = text.casefold().replace("ё", "е")
    basis = previous["basis_amount"]
    unit = {
        "g": r"(?:г(?:рамм\w*)?|g)",
        "ml": r"(?:мл|миллилитр\w*|ml)",
        "serving": r"(?:порци\w*|serving)",
    }[previous["basis_unit"]]
    basis_pattern = rf"\b(?:на|в|для)\s+{basis:g}(?:[.,]0+)?\s*{unit}\b"
    if not re.search(basis_pattern, text) or not re.search(
        r"исправ|указан|должн|правильн|верн|этикетк", text
    ):
        return previous
    result = dict(previous["nutrition"])
    estimated = set(previous.get("estimated_fields", ()))
    names = {
        "kcal": r"(?:калори\w*|энерг\w*|ккал)",
        "protein": r"бел(?:ок|к\w*)",
        "fat": r"жир\w*",
        "carbs": r"углевод\w*",
    }
    # Remove the basis phrase so its number cannot be mistaken for a nutrient.
    evidence = re.sub(basis_pattern, " ", text)
    for key, name in names.items():
        number = r"(\d+(?:[.,]\d+)?)"
        suffix = r"(?:ккал|калори\w*)?" if key == "kcal" else r"(?:г(?:рамм\w*)?)?"
        matches = re.findall(rf"\b{name}\s*[:=]?\s*{number}\s*{suffix}\b", evidence)
        matches += re.findall(rf"\b{number}\s*{suffix}\s+{name}\b", evidence)
        numbers = {float(value.replace(",", ".")) for value in matches}
        if len(numbers) == 1:
            value = numbers.pop()
            proposed = new["nutrition"][key]
            if 0 <= value <= 1_000_000 and proposed is not None and abs(proposed - value) < 1e-8:
                result[key] = value
                estimated.discard(key)
    return {
        **previous,
        "nutrition": result,
        "estimated_fields": sorted(estimated),
        **({"nutrition_source": "user"} if result != previous["nutrition"] else {}),
    }


def correction_label(previous, correction, text):
    """Apply only the model-extracted fields backed by the current user's words.

    Evidence is copied from the current input, not previous prompts/photos.
    The model interprets the language; the server validates source snippets,
    numeric values and units, converts the basis and preserves other fields.
    """

    def normalized(value):
        return " ".join(value.casefold().replace("ё", "е").split())

    source = normalized(text)
    question = (
        "Уточните, какие значения КБЖУ нужно исправить и на какое количество они указаны "
        "(например, на 100 г или 100 мл). Прежние данные сохранены."
    )

    def quote_present(quote):
        return normalized(quote) in source

    def contains_number(quote, value):
        numbers = re.findall(r"(?<![\d.,])-?\d+(?:[.,]\d+)?(?!\d|[.,]\d)", quote)
        if any(abs(float(number.replace(",", ".")) - value) < 1e-8 for number in numbers):
            return True
        # Speech-to-text sometimes spells out numerals. Validate common
        # cardinal numbers and decimal tenths/hundredths without depending
        # on a particular sentence structure.
        words = {
            "ноль": 0,
            "нуль": 0,
            "один": 1,
            "одна": 1,
            "одно": 1,
            "два": 2,
            "две": 2,
            "три": 3,
            "четыре": 4,
            "пять": 5,
            "шесть": 6,
            "семь": 7,
            "восемь": 8,
            "девять": 9,
            "десять": 10,
            "одиннадцать": 11,
            "двенадцать": 12,
            "тринадцать": 13,
            "четырнадцать": 14,
            "пятнадцать": 15,
            "шестнадцать": 16,
            "семнадцать": 17,
            "восемнадцать": 18,
            "девятнадцать": 19,
            "двадцать": 20,
            "тридцать": 30,
            "сорок": 40,
            "пятьдесят": 50,
            "шестьдесят": 60,
            "семьдесят": 70,
            "восемьдесят": 80,
            "девяносто": 90,
            "сто": 100,
            "ста": 100,
            "двести": 200,
            "триста": 300,
            "четыреста": 400,
            "пятьсот": 500,
            "шестьсот": 600,
            "семьсот": 700,
            "восемьсот": 800,
            "девятьсот": 900,
        }
        numeral = r"(?:" + "|".join(words) + r")"
        decimals = re.findall(
            rf"\b({numeral}(?:\s+{numeral})*)\s+цел(?:ая|ых|ое)\s+"
            rf"({numeral}(?:\s+{numeral})*)\s+(десят(?:ая|ых)|сот(?:ая|ых)|тысячн(?:ая|ых))\b",
            quote,
        )
        for integer, fraction, scale in decimals:
            denominator = (
                10 if scale.startswith("десят") else 100 if scale.startswith("сот") else 1000
            )
            number = (
                sum(words[w] for w in integer.split())
                + sum(words[w] for w in fraction.split()) / denominator
            )
            if abs(number - value) < 1e-8:
                return True
        if decimals:
            return False
        return any(
            abs(sum(words[w] for w in match.split()) - value) < 1e-8
            for match in re.findall(rf"\b{numeral}(?:\s+{numeral})*\b", quote)
        )

    units = {
        "g": r"\b(?:г|грамм\w*|g)\b",
        "ml": r"\b(?:мл|миллилитр\w*|ml)\b",
        "serving": r"\b(?:порци\w*|serving)\b",
    }
    basis_quote = normalized(correction.basis_quote)
    if (
        not quote_present(correction.basis_quote)
        or not contains_number(basis_quote, correction.basis_amount)
        or not re.search(units[correction.basis_unit], basis_quote)
    ):
        raise RuleError(question)

    values = {}
    names = {
        "kcal": r"\b(?:ккал|(?:кило)?калори\w*|энерг\w*)\b",
        "protein": r"\bбел(?:ок|к\w*)\b",
        "fat": r"\bжир\w*\b",
        "carbs": r"\bуглевод\w*\b",
    }
    for key, change in correction.fields.items():
        quote = normalized(change.quote).replace(basis_quote, " ")
        if (
            not quote_present(change.quote)
            or not contains_number(quote, change.value)
            or not re.search(names[key], quote)
            or any(re.search(pattern, quote) for metric, pattern in names.items() if metric != key)
        ):
            raise RuleError(question)
        values[key] = change.value

    basis_amount, basis_unit = previous["basis_amount"], previous["basis_unit"]
    supplied_unit = correction.basis_unit
    if basis_unit == supplied_unit:
        factor = basis_amount / correction.basis_amount
    else:
        density = previous.get("density")
        factors = {
            "g": 1,
            "ml": density,
            "serving": previous.get("serving_mass")
            or (previous.get("serving_volume") or 0) * (density or 0),
        }
        old, supplied = factors[basis_unit], factors[supplied_unit]
        if old and supplied:
            factor = basis_amount * old / (correction.basis_amount * supplied)
        elif set(values) == set(METRICS) and previous.get("unit") == supplied_unit:
            # A complete new nutrition column can replace the old basis
            # without inventing a density or changing the consumed amount.
            basis_amount, basis_unit = correction.basis_amount, supplied_unit
            factor = 1
        else:
            raise RuleError(
                "Уточните значения в исходных единицах или укажите перевод между граммами "
                "и миллилитрами. Прежние данные сохранены."
            )
    corrected = {**previous["nutrition"], **{key: value * factor for key, value in values.items()}}
    if any(value is not None and not 0 <= value <= 1_000_000 for value in corrected.values()):
        raise RuleError(question)
    known = {
        **previous,
        "nutrition": corrected,
        "basis_amount": basis_amount,
        "basis_unit": basis_unit,
        "nutrition_source": "user",
        "estimated_fields": sorted(set(previous.get("estimated_fields", ())) - values.keys()),
    }
    if known.get("amount"):
        # A nutrition-only correction does not change the already chosen portion.
        known.update(target_nutrient=None, target_amount=None, packages_consumed=None)
    label = Label(
        name=known["name"],
        energy=corrected["kcal"],
        protein=corrected["protein"],
        fat=corrected["fat"],
        carbs=corrected["carbs"],
        basis_amount=basis_amount,
        basis_unit=basis_unit,
        consumed_amount=known.get("amount"),
        consumed_unit=known.get("unit"),
        serving_mass=known.get("serving_mass"),
        serving_volume=known.get("serving_volume"),
        density=known.get("density"),
        density_estimated=bool(known.get("density_estimated")),
        package_mass=known.get("package_mass"),
        package_volume=known.get("package_volume"),
        packages_consumed=known.get("packages_consumed"),
        target_nutrient=known.get("target_nutrient"),
        target_amount=known.get("target_amount"),
        count=known.get("count"),
        nutrition_source="user",
    )
    return known, label


def safe_copy(value):
    if (
        not value
        or not re.search(r"[А-Яа-яЁё]", value)
        or re.search(r"https?://|www\.", value, re.IGNORECASE)
    ):
        return None
    return value.strip()


def apply_label(app, draft, pending):
    if (
        pending.get("missing_name")
        or not pending.get("amount")
        or any(value is None for value in pending["nutrition"].values())
    ):
        app.edit_draft(draft, pending=pending)
        return
    food = Food(
        name=pending["name"],
        amount=pending["amount"],
        unit=pending.get("unit") or pending["basis_unit"],
        basis_amount=pending["basis_amount"],
        basis_unit=pending["basis_unit"],
        basis=Nutrition(**pending["nutrition"]),
        serving_mass=pending.get("serving_mass"),
        density=pending.get("density"),
        item_count=pending.get("count"),
    )
    app.edit_draft(
        draft, items=[food.snapshot()], pending=None, question=None, awaiting_label=False
    )


@dataclass
class RecognitionDrafts:
    drafts: list[Draft] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def resolve_food_day(app, value, *, default, calendar_today):
    if value == "yesterday":
        value = (date.fromisoformat(calendar_today) - timedelta(days=1)).isoformat()
    return app.resolve_day(value or default, clarify=True)


def piece_mass(text):
    match = re.search(
        r"(?:одна штука|каждая штука|один экземпляр|один [а-яё-]+)\s+весит\s+"
        r"(\d+(?:[.,]\d+)?)\s*(?:г\b|грамм[а-я]*\b)",
        text,
        re.IGNORECASE,
    )
    if match:
        mass = float(match[1].replace(",", "."))
        return mass if 0 < mass <= 100_000 else None
    return None


def update_food_drafts(
    app,
    recognition,
    *,
    text,
    default_day,
    calendar_today,
    draft=None,
    reservation=None,
    mentioned_day=None,
    label_photo=False,
    keep_invalid_days=False,
    fresh_label_evidence=False,
):
    """Stage food candidates inside the caller's transaction."""
    app.require_diary()
    result = RecognitionDrafts()
    candidates = [
        item for item in recognition.candidates if item.kind in ("food", "clarify", "label")
    ]
    if label_photo:
        candidates = [
            item
            for item in candidates
            if item.kind == "label" or item.kind == "clarify" and item.clarification == "label"
        ]
        if len(candidates) != 1:
            raise RuleError("Не удалось прочитать одну этикетку. Пришлите чёткое фото таблицы.")
    if keep_invalid_days:
        candidates.extend(
            item.model_copy(update={"kind": "clarify", "clarification": "food"})
            for item in recognition.candidates
            if item.kind == "ambiguous"
        )
    if not candidates:
        answer = next(
            (safe_copy(item.answer) for item in recognition.candidates if item.answer), None
        )
        raise RuleError(answer if keep_invalid_days and draft and answer else FOOD_INPUT_HINT)
    if keep_invalid_days:
        # Keep each recordable dish independently addressable. A model clarification
        # never consumes an unrelated valid preview.
        separated = []
        for item in candidates:
            if item.kind == "clarify" and item.foods:
                separated.extend(
                    item.model_copy(
                        update={
                            "kind": "food",
                            "clarification": None,
                            "foods": [food],
                            "uncertainty_note": None,
                        }
                    )
                    for food in item.foods
                )
                separated.append(item.model_copy(update={"foods": []}))
            elif item.kind == "food" and len(item.foods) > 1:
                separated.extend(
                    item.model_copy(update={"foods": [food], "uncertainty_note": None})
                    for food in item.foods
                )
            else:
                separated.append(item)
        candidates = separated
        # A correction is scoped to the selected existing candidate, not an
        # instruction to replace a collection or silently create extra dishes.
        if any(item.nutrition_correction for item in candidates) and not (
            draft and (draft.data.get("items") or draft.data.get("pending"))
        ):
            raise RuleError("Уточните, для какого блюда нужно исправить КБЖУ.")
        if draft and (draft.data.get("items") or draft.data.get("pending")):
            if len(candidates) != 1:
                raise RuleError("Уточните только выбранное блюдо. Предыдущие данные сохранены.")
            if candidates[0].kind == "clarify" and draft.data.get("items"):
                raise RuleError(
                    safe_copy(candidates[0].answer) or FOOD_QUESTIONS[candidates[0].clarification]
                )
            if draft.data.get("pending") and candidates[0].kind != "label":
                raise RuleError("Уточните данные этикетки. Известные значения сохранены.")
            known = draft.data.get("pending") or draft.data.get("label_source")
            correction = candidates[0].nutrition_correction
            if correction:
                if not known and len(draft.data.get("items", [])) == 1:
                    food = Food.from_snapshot(draft.data["items"][0])
                    known = {
                        "name": food.name,
                        "basis_amount": food.basis_amount,
                        "basis_unit": food.basis_unit,
                        "nutrition": food.basis.model_dump(),
                        "amount": food.amount,
                        "unit": food.unit,
                        "density": food.density,
                        "serving_mass": food.serving_mass,
                        "count": food.item_count,
                    }
                if (
                    not known
                    or candidates[0].kind != "label"
                    or label_identity(known["name"]) != label_identity(candidates[0].label.name)
                ):
                    raise RuleError(
                        "Уточните, для какого блюда нужно исправить КБЖУ. Прежние данные сохранены."
                    )
                known, label = correction_label(known, correction, text)
                # The full model-generated label is not authoritative. Use
                # only the verified patch and preserve all other old fields.
                candidates[0] = candidates[0].model_copy(
                    update={
                        "label": label,
                        "estimated_fields": [],
                        "estimated": False,
                        "uncertainty": None,
                        "uncertainty_note": None,
                    }
                )
                app.edit_draft(draft, pending=known)
            elif known:
                proposed = candidates[0].label.pending() if candidates[0].kind == "label" else None
                # A fresh photograph of the same product can supersede an
                # earlier catalogue result. Do not mix conflicting columns.
                if (
                    fresh_label_evidence
                    and proposed
                    and known.get("nutrition_source") in ("catalogue", "estimate")
                    and proposed.get("nutrition_source") == "label"
                    and label_identity(known["name"]) == label_identity(proposed["name"])
                    and any(value is not None for value in proposed["nutrition"].values())
                ):
                    known = {
                        **proposed,
                        "amount": proposed.get("amount") or known.get("amount"),
                        "unit": proposed.get("unit") or known.get("unit"),
                    }
                if proposed:
                    known = explicitly_corrected_label(known, proposed, text)
                if proposed is None or not compatible_labels(known, proposed):
                    raise RuleError(
                        "Уточните, какие КБЖУ нужно исправить и на какое количество они указаны. Прежние данные сохранены."
                    )
                app.edit_draft(draft, pending=known)

    if (
        draft
        and draft.kind == "meal"
        and any(item.kind == "food" and item.foods for item in candidates)
    ):
        candidates = [item for item in candidates if item.kind != "label"]
    per_piece = piece_mass(text)
    count_conflict = False
    if per_piece and draft and draft.kind == "food":
        label_candidates = [item for item in candidates if item.kind == "label"]
        food_candidates = [item for item in candidates if item.kind == "food"]
        if (
            len(label_candidates) == len(food_candidates) == 1
            and len(food_candidates[0].foods) == 1
            and (
                not keep_invalid_days
                or (
                    label_identity(label_candidates[0].label.name)
                    == label_identity(food_candidates[0].foods[0].name)
                    and label_candidates[0].day == food_candidates[0].day
                )
            )
        ):
            label_candidate, food_candidate = label_candidates[0], food_candidates[0]
            stated_label_count = label_candidate.label.count
            estimated_food_count = food_candidate.foods[0].item_count
            count_conflict = bool(
                stated_label_count
                and estimated_food_count
                and stated_label_count != estimated_food_count
            )
            merged = label_candidate.model_copy(
                update={
                    "label": label_candidate.label.model_copy(
                        update={"count": stated_label_count or estimated_food_count}
                    )
                }
            )
            candidates = [
                item for item in candidates if item not in (label_candidate, food_candidate)
            ]
            candidates.append(merged)
    groups = {}
    for item in candidates:
        if not label_photo and draft and draft.kind in ("meal", "edit") and item.day:
            raise RuleError("Измените дату отдельным действием в истории.")
        try:
            selection = resolve_food_day(
                app,
                None if label_photo else item.day or mentioned_day,
                default=default_day,
                calendar_today=calendar_today,
            )
            day, ambiguous = selection.id, ()
        except AmbiguousDay as error:
            day, ambiguous = None, tuple(row.id for row in error.matches)
        except RuleError as error:
            if keep_invalid_days:
                day, ambiguous = None, ("invalid",)
            elif len(candidates) == 1:
                raise
            else:
                result.issues.append(str(error))
                continue
        # Labels remain independent even when they have the same units.
        group_key = (
            day,
            ambiguous,
            len(groups) if item.kind == "label" or keep_invalid_days else None,
        )
        groups.setdefault(group_key, []).append(item)
    if draft and draft.kind in ("meal", "edit") and len(groups) > 1:
        raise RuleError("Уточните, какую позицию хотите изменить.")
    if sum(len(item.foods) for item in candidates) > 25:
        raise RuleError("Разделите список на несколько сообщений.")

    for (day, ambiguous, _), group in groups.items():
        question = next((item for item in group if item.kind == "clarify"), None)
        label = next((item.label for item in group if item.kind == "label"), None)
        foods = [food for item in group for food in item.foods]
        if per_piece and not label and len(foods) == 1 and foods[0].basis_unit == "g":
            food = foods.pop()
            label = Label(
                name=food.name,
                basis_amount=food.basis_amount,
                count=food.item_count,
                energy=food.basis.kcal,
                protein=food.basis.protein,
                fat=food.basis.fat,
                carbs=food.basis.carbs,
            )
        items = [food.snapshot() for food in foods]
        candidate = draft if not result.drafts else None
        if (
            keep_invalid_days
            and candidate
            and label
            and candidate.data.get("pending")
            and not compatible_labels(candidate.data["pending"], label.pending())
        ):
            # Keep conflicting label sources independent. Do not overwrite or
            # relabel the earlier incomplete group before explicit review.
            raise RuleError(
                "Этикетка не совпадает с предыдущей. Проверьте продукт; прежние данные сохранены."
            )
        if candidate is None:
            candidate = app.draft("food", items=[], reservation=reservation)
        if items and candidate.kind == "edit" and len(items) != 1:
            raise RuleError("Для замены укажите одну позицию.")
        comment = safe_copy(
            next(
                (
                    getattr(item, "uncertainty_note", None)
                    for item in group
                    if getattr(item, "uncertainty_note", None)
                ),
                None,
            )
            or (
                recognition.uncertainty_comment
                if not keep_invalid_days or len(groups) == 1
                else None
            )
        )
        if comment and (len(re.findall(r"[.!?]+(?:\s|$)", comment)) > 2 or "\n" in comment):
            comment = None
        if not comment:
            reasons = list(
                dict.fromkeys(
                    FOOD_UNCERTAINTY[item.uncertainty] for item in group if item.uncertainty
                )
            )
            if not reasons and any(item.estimated for item in group):
                reasons = [
                    "некоторые исходные данные для расчёта неизвестны"
                    if keep_invalid_days
                    else "порция или состав оценены"
                ]
            if reasons:
                comment = ", ".join(reasons).capitalize() + "."
                if not keep_invalid_days:
                    comment += " Пищевая ценность указана приблизительно."
        if keep_invalid_days:
            material = any(
                item.estimated or item.uncertainty or getattr(item, "estimated_fields", [])
                for item in group
            )
            comment = comment if material else None
            if comment:
                prefix = "Недостаточно данных для точной оценки пищевой ценности."
                comment = f"{prefix} {comment.removeprefix(prefix).strip()}".strip()
        answers = list(
            dict.fromkeys(answer for item in group if (answer := safe_copy(item.answer)))
        )
        update = {
            "day": day,
            "ambiguous": list(ambiguous),
            "processing": False,
            "request_photos": [],
            "unchanged": False,
            "awaiting_label": bool(question and question.clarification == "label"),
            "label_record": bool(label),
            "question": FOOD_QUESTIONS[question.clarification] if question else None,
            "estimated": any(item.estimated for item in group),
            "uncertainty": [comment] if comment else [],
            "model_answer": " ".join(answers) or None,
        }
        if keep_invalid_days:
            hint = next(
                (
                    getattr(item, "candidate_name", None)
                    for item in group
                    if getattr(item, "candidate_name", None)
                ),
                None,
            )
            update["candidate_hint"] = (
                items[0]["name"]
                if len(items) == 1
                else label.name
                if label
                else hint or candidate.data.get("candidate_hint")
            )
        if items:
            update.update(items=items, pending=None)
        app.edit_draft(candidate, **update)
        if label:
            existing = candidate.data.get("items", [])
            if per_piece:
                previous = existing[0].get("item_count") if len(existing) == 1 else None
                count = previous or label.count
                if count_conflict or previous and label.count and previous != label.count:
                    count = None
                label = label.model_copy(
                    update={
                        "consumed_amount": per_piece * count if count else None,
                        "consumed_unit": "g",
                        "serving_mass": per_piece,
                        "count": count,
                    }
                )
                if not count:
                    app.edit_draft(candidate, items=[], question="Сколько штук было в порции?")
            known = candidate.data.get("pending")
            pending = merge_label(label, known)
            if label_photo and len(existing) == 1 and not pending.get("amount"):
                previous = existing[0]
                if label_identity(previous["name"]) == label_identity(label.name):
                    pending = {**pending, "amount": previous["amount"], "unit": previous["unit"]}
            if known and not label_photo and not compatible_labels(known, pending):
                # A new product never overwrites an unfinished label.
                candidate = app.draft("food", items=[], day=day, reservation=reservation)
            if keep_invalid_days:
                estimated = [key for item in group for key in getattr(item, "estimated_fields", [])]
                pending = recover_mini_label(pending, estimated)
                notes = list(candidate.data.get("uncertainty", []))
                if (
                    pending.get("density_estimated")
                    and pending.get("density")
                    and pending.get("unit") != pending.get("basis_unit")
                    and "ml" in (pending.get("unit"), pending.get("basis_unit"))
                ):
                    notes.append(
                        f"Плотность продукта оценена: {pending['density']:g} г/мл. Количество приблизительное."
                    )
                if pending["estimated_fields"]:
                    names = {
                        "kcal": "калории",
                        "protein": "белки",
                        "fat": "жиры",
                        "carbs": "углеводы",
                    }
                    notes.append(
                        "Приблизительно оценены: "
                        + ", ".join(names[key] for key in pending["estimated_fields"])
                        + ". Проверьте значения."
                    )
                if pending["missing_name"]:
                    app.edit_draft(candidate, question=FOOD_QUESTIONS["food"])
                elif not pending.get("amount"):
                    app.edit_draft(candidate, question=FOOD_QUESTIONS["portion"])
                elif any(value is None for value in pending["nutrition"].values()):
                    app.edit_draft(candidate, question=FOOD_QUESTIONS["label"])
                app.edit_draft(
                    candidate,
                    uncertainty=notes,
                    estimated=bool(notes) or candidate.data.get("estimated", False),
                )
                # The label remains a separate source even after the portion
                # becomes known. Subsequent model corrections cannot replace it.
                app.edit_draft(candidate, label_source=pending)
            if keep_invalid_days:
                try:
                    apply_label(app, candidate, pending)
                except ValueError:
                    if existing:
                        raise RuleError("Не удалось уточнить порцию. Предыдущие данные сохранены.")
                    app.edit_draft(candidate, pending=pending, question=FOOD_QUESTIONS["portion"])
                if existing and candidate.data.get("pending"):
                    raise RuleError("Не удалось уточнить этикетку. Предыдущие данные сохранены.")
            else:
                apply_label(app, candidate, pending)
        result.drafts.append(candidate)

    return result
