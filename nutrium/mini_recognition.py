"""Versioned food-only jobs, shared quota and domain drafts; no Telegram messages."""

import base64
import re
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep

from nutrium.application import DRAFT_TTL, uid
from nutrium.beta import prepare_model_call, record_model_result
from nutrium.domain import RuleError
from nutrium.integrations import (
    Outcome,
    chat_completion,
    gtin,
    polza,
    product_lookup,
    redact,
    transcribe,
)
from nutrium.mini_service import flat, media_image, open_draft, select_day
from nutrium.providers import RouteCircuit, route_order
from nutrium.recognition import (
    Label,
    MiniFoodCandidate,
    MiniFoodRecognition,
    label_identity,
    missing_label_name,
    update_food_drafts,
)
from nutrium.storage import Draft, Job
from nutrium.telegram_identity import TelegramDiary

ROUTE_CIRCUIT = RouteCircuit()


def food_words(name):
    return [
        word
        for word in label_identity(re.sub(r"\d+(?:[.,]\d+)?", " ", name)).split()
        if len(word) >= 3
        and not word.isdigit()
        and word not in {"блюдо", "продукт", "порция", "еда", "для", "без"}
    ]


def shared_food_word(left, right):
    return any(a == b or a[:4] == b[:4] for a in food_words(left) for b in food_words(right))


def protected_correction(candidate, group, text):
    """An unrelated identity cannot overwrite a recordable sibling by model reference alone."""
    if not group or len(group.get("items", [])) != 1:
        return candidate
    old = group["items"][0]["name"]
    new = (
        candidate.label.name
        if candidate.label
        else (candidate.foods[0].name if len(candidate.foods) == 1 else None)
    )
    if not new:
        return candidate
    normalized = label_identity(text)
    old_specific = [word for word in food_words(old) if not shared_food_word(word, new)]
    new_specific = [word for word in food_words(new) if not shared_food_word(word, old)]
    old_mentioned = any(
        shared_food_word(word, normalized) for word in old_specific or food_words(old)
    )
    new_mentioned = any(
        shared_food_word(word, normalized) for word in new_specific or food_words(new)
    )
    # Explicit addition takes precedence over an incorrectly returned reference.
    adding = re.match(
        r"(?:(?:и|а)\s+)?(?:добав\w*|еще|плюс|также|съел\w*|выпил\w*)\b(?:\s+еще\b)?", normalized
    )
    # Require evidence of both products for an explicit identity replacement.
    if re.search(r"\b(?:замен\w*|вместо)\b", normalized) and old_mentioned and new_mentioned:
        return candidate
    # A bare new name (possibly with a quantity) is a normal addition.
    words = food_words(normalized[adding.end() :] if adding else normalized)
    quantity_words = {
        "грамм",
        "грамма",
        "граммов",
        "мл",
        "порция",
        "порции",
        "штук",
        "штуки",
        "килограмм",
        "килограмма",
        "литр",
        "литра",
    }
    contextual = re.match(r"(?:без|с|со|на|из)\b", normalized)
    # A model may correctly expand an existing dish's name when the user
    # adds an ingredient. Do not duplicate the whole dish in that case.
    related = shared_food_word(old, new)
    ingredient_change = related and not old_specific and not old_mentioned
    if (
        not contextual
        and not ingredient_change
        and (adding or old_specific)
        and words
        and all(word in quantity_words or shared_food_word(word, new) for word in words)
        and new_mentioned
    ):
        return candidate.model_copy(update={"candidate_ref": "new"})
    if label_identity(old) == label_identity(new) or (
        related and (not old_specific or not new_specific or old_mentioned or contextual)
    ):
        return candidate
    raise RuleError(
        f"Добавить «{new}» или заменить «{old}»? Прежние блюда сохранены. "
        f"Напишите «добавь {new}» или «замени {old} на {new}»."
    )


def normalize_audio(encoded):
    if not isinstance(encoded, str) or len(encoded) > 16 * 1024 * 1024:
        raise RuleError("Аудиозапись слишком большая.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if raw.startswith(b"OggS"):
            container = "ogg"
        elif raw.startswith(b"\x1a\x45\xdf\xa3"):
            container = "matroska"
        elif raw[4:8] == b"ftyp":
            container = "mov"
        else:
            raise RuleError("Неподдерживаемый формат аудиозаписи.")
        with tempfile.TemporaryDirectory() as directory:
            source, result = Path(directory) / "input", Path(directory) / "output.ogg"
            source.write_bytes(raw)
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-f",
                    container,
                    "-i",
                    str(source),
                    "-map",
                    "0:a:0",
                    "-t",
                    "121",
                    "-ac",
                    "1",
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "32k",
                    str(result),
                ],
                check=True,
                timeout=20,
                capture_output=True,
            )
            duration = float(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "default=noprint_wrappers=1:nokey=1",
                        str(result),
                    ],
                    timeout=5,
                )
            )
            if duration > 120.1 or result.stat().st_size > 4 * 1024 * 1024:
                raise RuleError("Аудиозапись должна быть не длиннее двух минут.")
            return base64.b64encode(result.read_bytes()).decode()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        raise RuleError("Не удалось прочитать аудиозапись.") from error


def enqueue(app, data):
    app.require_diary()
    if not app.settings.recognition_available:
        raise RuleError("Распознавание сейчас недоступно. Запишите вручную.")
    if any(
        d.kind in ("food", "edit") and d.data.get("mini") and d.data.get("processing")
        for d in app.open_drafts()
    ):
        raise RuleError("Дождитесь окончания распознавания или отмените его.")
    if data.get("retry") is True:
        row = open_draft(app, data)
        if (
            row.kind not in ("food", "edit")
            or row.data.get("processing")
            or not row.data.get("error")
        ):
            raise RuleError("Повторное распознавание сейчас недоступно.")
        if not (row.data.get("input_text") or row.data.get("media") or row.data.get("audio")):
            raise RuleError("Добавьте описание, фото или голос заново.")
        reservation = row.data.get("reservation") or row.data.get("workflow") or uid()
        app.reserve_food(reservation)
        app.edit_draft(
            row, processing=True, reservation=reservation, workflow=reservation, error=None
        )
        app.job("mini_food", uid(), {"draft": row.id, "version": row.version})
        return row
    text = data.get("text", "").strip()
    photos = data.get("photos", [])
    if len(text) > 3000 or not isinstance(photos, list) or len(photos) > 8:
        raise RuleError("До восьми фото и 3000 символов.")
    media = [media_image(photo) for photo in photos]
    if sum(len(base64.b64decode(item["image"])) for item in media) > 8 * 1024 * 1024:
        raise RuleError("Общий размер фотографий слишком большой.")
    audio = normalize_audio(data["audio"]) if data.get("audio") else None
    if not (text or media or audio):
        raise RuleError("Опишите еду, добавьте фото или голос.")
    if data.get("id"):
        row = open_draft(app, data)
        if row.kind not in ("food", "edit") or row.data.get("processing"):
            raise RuleError("Дождитесь окончания обработки.")
        updates = {}
        if row.data.get("manual_input") and "review_items" not in data and row.data.get("items"):
            raise RuleError("Сначала завершите изменения блюда.")
        if data.get("review_day"):
            updates.update(day=select_day(app, data["review_day"]).id, ambiguous=[])
        if "review_items" in data:
            updates["manual_input"] = None
            items = [flat(item) for item in data["review_items"]]
            if not items or len(items) > 25 or (row.kind == "edit" and len(items) != 1):
                raise RuleError("Проверьте блюда.")
            updates["items"] = items
            # Explicit, validated manual edit supersedes the old label source;
            # model-only corrections never do.
            if row.data.get("label_source"):
                old = row.data.get("items", [])
                if (
                    len(old) != 1
                    or len(items) != 1
                    or any(
                        items[0].get(k) != flat(old[0]).get(k)
                        for k in ("name", "basis", "basis_amount", "basis_unit")
                    )
                ):
                    updates["label_source"] = None
                else:
                    updates["label_source"] = {
                        **row.data["label_source"],
                        "amount": items[0]["amount"],
                        "unit": items[0]["unit"],
                    }
        if updates:
            app.edit_draft(row, **updates)
        if row.data.get("ambiguous") or not row.data.get("day"):
            raise RuleError("Сначала выберите точную дату записи.")
        if len(row.data.get("items", [])) > 1:
            raise RuleError("Выберите отдельное блюдо для уточнения.")
    else:
        if any(
            draft.kind in ("food", "edit") and draft.data.get("mini") for draft in app.open_drafts()
        ):
            raise RuleError("Отмените текущую запись еды и попробуйте снова.")
        row = app.new_food([], day=select_day(app, data.get("day")).id)
    correction_groups = []
    if "groups" in data:
        refs = data["groups"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 25:
            raise RuleError("Проверьте блюда.")
        group_rows = [open_draft(app, ref) for ref in refs]
        if (
            row.id not in {g.id for g in group_rows}
            or len({g.id for g in group_rows}) != len(group_rows)
            or any(
                g.kind != "food"
                or not g.data.get("mini")
                or g.data.get("processing")
                or g.data.get("ambiguous")
                or not g.data.get("day")
                for g in group_rows
            )
        ):
            raise RuleError("Сначала проверьте блюда и даты.")
        correction_groups = [
            {
                "id": g.id,
                "version": g.version,
                "items": g.data.get("items", []),
                "candidate_name": g.data.get("candidate_hint"),
                "pending_label": g.data.get("pending") or g.data.get("label_source"),
                "question": g.data.get("question"),
                "day": g.data.get("day"),
            }
            for g in group_rows
        ]
    reservation = row.data.get("reservation") or row.data.get("workflow") or uid()
    app.reserve_food(reservation)
    if not app.record("mini_source", reservation):
        app.record(
            "mini_source",
            reservation,
            {
                "text": redact(text, dates=False),
                "media": media,
            },
        )
    else:
        app.record("mini_source", reservation).created = app.now
    app.edit_draft(
        row,
        mini=True,
        template=bool(row.data.get("template") or data.get("template") is True),
        processing=True,
        reservation=reservation,
        workflow=reservation,
        origin_day=row.data.get("origin_day") or row.data.get("day"),
        media=media,
        audio=audio,
        input_text=text,
        correction_groups=correction_groups,
        error=None,
    )
    app.job("mini_food", uid(), {"draft": row.id, "version": row.version})
    return row


def current(app, job, attempt):
    if (
        not app
        or not job
        or job.generation != app.account.generation
        or job.status != "running"
        or job.attempts != attempt
        or app.access() not in ("trial", "paid")
    ):
        return None
    row = app.db.get(Draft, job.data.get("draft"))
    if (
        not row
        or row.owner != app.owner
        or row.state != "open"
        or row.version != job.data.get("version")
        or row.updated + DRAFT_TTL <= app.now
    ):
        return None
    return row


def fail(app, job, row, message):
    if row:
        reservation = row.data.get("reservation")
        # Keep bounded normalized input in the active draft for explicit retry.
        # If a correction fails, the previously reviewed foods remain intact.
        app.edit_draft(
            row,
            processing=False,
            error=message,
            workflow=reservation,
            reservation=reservation if row.data.get("items") else None,
        )
        app.release_food_reservation(reservation)
    job.status, job.data = "failed", {}


def catalogue_label(catalogue, candidate=None, *, only_catalogue=False):
    """Merge evidence on a common basis without confusing a package and a serving."""
    known = catalogue.pending()
    proposed = None
    extracted = candidate.label if candidate and candidate.kind == "label" else None
    if extracted:
        proposed = extracted.pending()
    elif candidate and len(candidate.foods) == 1:
        food = candidate.foods[0]
        proposed = {
            "name": food.name,
            "nutrition": food.basis.model_dump(),
            "basis_amount": food.basis_amount,
            "basis_unit": food.basis_unit,
            "amount": food.amount,
            "unit": food.unit,
            "count": food.item_count,
            "serving_mass": food.serving_mass,
            "density": food.density,
        }
    proposed = proposed or {}
    direct = bool(
        extracted
        and extracted.nutrition_source in ("user", "label")
        and not only_catalogue
        and any(v is not None for v in proposed["nutrition"].values())
    )
    # A name-only catalogue entry has no authoritative nutrition basis.
    # In particular its default 100 g must not prevent a volume-based estimate
    # for an identified drink when no density is known.
    estimate_basis = bool(
        proposed
        and not direct
        and not missing_label_name(known["name"])
        and all(value is None for value in known["nutrition"].values())
        and any(value is not None for value in proposed["nutrition"].values())
    )
    primary, secondary = (proposed, known) if direct or estimate_basis else (known, proposed)
    values = dict(primary["nutrition"])
    estimated = (
        [key for key, value in values.items() if value is not None] if estimate_basis else []
    )
    # Serving sizes from two sources need not describe the same serving.
    serving = (
        primary
        if primary.get("serving_mass")
        or primary.get("serving_volume")
        or primary["basis_unit"] == "serving"
        else secondary
    )
    mass = serving.get("serving_mass")
    volume = serving.get("serving_volume")
    density = proposed.get("density") or known.get("density")
    package = proposed if proposed.get("package_mass") or proposed.get("package_volume") else known
    if secondary:
        source, destination = secondary["basis_unit"], primary["basis_unit"]
        factor = None
        if source == destination and source != "serving":
            factor = primary["basis_amount"] / secondary["basis_amount"]
        else:

            def grams(data):
                return {
                    "g": 1,
                    "ml": density,
                    "serving": data.get("serving_mass")
                    or (
                        data["serving_volume"] * density
                        if data.get("serving_volume") and density
                        else None
                    ),
                }[data["basis_unit"]]

            src, dst = grams(secondary), grams(primary)
            if src and dst:
                factor = primary["basis_amount"] / secondary["basis_amount"] * dst / src
        # A conflicting catalogue column is not reliable even for missing fields.
        if (
            direct
            and factor is not None
            and any(
                value is not None
                and secondary["nutrition"][key] is not None
                and abs(value - secondary["nutrition"][key] * factor) > max(0.1, 0.05 * value)
                for key, value in values.items()
            )
        ):
            factor = None
        if factor is not None and not (only_catalogue and missing_label_name(known["name"])):
            for key, value in values.items():
                supplied = secondary["nutrition"].get(key)
                if value is None and supplied is not None and 0 <= supplied * factor <= 1_000_000:
                    values[key] = supplied * factor
                    if not direct or (candidate and key in candidate.estimated_fields):
                        estimated.append(key)
    name = known["name"] if estimate_basis else primary["name"]
    if (
        proposed
        and not missing_label_name(proposed["name"])
        and not (only_catalogue and missing_label_name(known["name"]))
        and (missing_label_name(name) or not re.search(r"[А-Яа-яЁё]", name))
    ):
        name = proposed["name"]
    label = Label(
        name=name,
        energy=values["kcal"],
        protein=values["protein"],
        fat=values["fat"],
        carbs=values["carbs"],
        basis_amount=primary["basis_amount"],
        basis_unit=primary["basis_unit"],
        serving_mass=mass,
        serving_volume=volume,
        density=density,
        density_estimated=bool(
            proposed.get("density_estimated")
            if proposed.get("density")
            else known.get("density_estimated")
        ),
        package_mass=package.get("package_mass"),
        package_volume=package.get("package_volume"),
        packages_consumed=extracted.packages_consumed if extracted else None,
        consumed_amount=proposed.get("amount"),
        consumed_unit=proposed.get("unit"),
        target_nutrient=extracted.target_nutrient if extracted else None,
        target_amount=extracted.target_amount if extracted else None,
        nutrition_source=(
            extracted.nutrition_source if direct else "estimate" if estimate_basis else "catalogue"
        ),
        count=proposed.get("count"),
    )
    return MiniFoodCandidate(
        kind="label",
        label=label,
        day=candidate.day if candidate else None,
        estimated=bool(estimated) or bool(candidate and candidate.estimated),
        uncertainty=candidate.uncertainty if candidate else None,
        uncertainty_note=candidate.uncertainty_note if candidate else None,
        estimated_fields=list(
            dict.fromkeys(estimated + (candidate.estimated_fields if direct else []))
        ),
    )


def preserve_catalogue(recognition, labels, *, only_catalogue=False):
    if not labels:
        return recognition
    candidates = []
    matched = set()
    for candidate in recognition.candidates if recognition else []:
        names = {
            label_identity(name)
            for name in [
                candidate.candidate_name,
                candidate.label.name if candidate.label else None,
                *(food.name for food in candidate.foods),
            ]
            if name
        }
        ref = candidate.catalogue_ref
        if ref is None:
            matches = [i for i, label in enumerate(labels) if label_identity(label.name) in names]
            if len(matches) == 1:
                ref = matches[0]
        if (
            candidate.kind in ("label", "food", "clarify")
            and ref is not None
            and 0 <= ref < len(labels)
            and len(candidate.foods) <= 1
        ):
            candidates.append(
                catalogue_label(labels[ref], candidate, only_catalogue=only_catalogue)
            )
            matched.add(ref)
        elif not only_catalogue:
            candidates.append(candidate)
    # Do not silently drop evidence if the provider cannot resolve a product.
    # Without an identified portion this becomes a manual preview, never a diary write.
    candidates.extend(catalogue_label(label) for i, label in enumerate(labels) if i not in matched)
    return MiniFoodRecognition(
        candidates=candidates,
        uncertainty_comment=recognition.uncertainty_comment if recognition else None,
    )


def run(factory, settings, owner, key):
    now = lambda: datetime.now(UTC)
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job:
            return
        attempt = job.attempts
        row = current(app, job, attempt)
        if not row:
            job.status, job.data = "canceled", {}
            return
        data = dict(row.data)
        source = app.record("mini_source", data.get("workflow") or data["reservation"])
        source_data = dict(source.data) if source else {}
        calendar_today = app.today.isoformat()
        # Distinct accounting slots for voice, recognition, catalogue refinement
        # and two transient provider retries shared by both recognition calls.
        slot = attempt * 8
        if data.get("audio") and not prepare_model_call(app, job, "voice", attempt=slot):
            fail(app, job, row, "Лимит обработки исчерпан. Попробуйте позже.")
            return
    text = redact(data.get("input_text", ""), dates=False)
    if data.get("audio"):
        voice = transcribe(settings, base64.b64decode(data["audio"]))
        with factory.begin() as db:
            record_model_result(db, key, slot, voice, now())
            app = TelegramDiary.open(db, settings, owner, now())
            job = db.get(Job, key)
            if not (row := current(app, job, attempt)):
                return
            if not voice.value:
                fail(app, job, row, "Не удалось распознать голос. Попробуйте текстом.")
                return
        text += "\n" + redact(str(voice.value), dates=False)
    # Original evidence stays in one bounded workflow record. New photos
    # take precedence for a correction, without deleting the original input.
    media = data.get("media", []) or source_data.get("media", [])
    labels = []
    barcodes = {}

    def lookup(code):
        if not isinstance(code, str) or not gtin(code) or len(barcodes) >= 8:
            return
        # UPC-A and a zero-prefixed EAN-13 identify the same GTIN.
        canonical = code.zfill(14)
        if canonical in barcodes:
            return
        barcodes[canonical] = code
        label, _ = product_lookup(settings, code)
        if label:
            labels.append(label)

    def catalogue():
        return [
            {**label.model_dump(mode="json"), "catalogue_ref": i} for i, label in enumerate(labels)
        ]

    for item in media:
        lookup(item.get("barcode"))
    payload = {
        "text": text,
        "calendar_today": calendar_today,
        "previous": [flat(item) for item in data.get("items", [])],
        "source_text": source_data.get("text", "")
        if data.get("candidate_hint") or data.get("items") or data.get("pending")
        else "",
        "selected_candidate": data.get("candidate_hint"),
        "question": data.get("question"),
        "pending_label": data.get("pending") or data.get("label_source"),
        "catalogue": catalogue(),
        **({"known_barcodes": list(barcodes.values())} if media else {}),
        **(
            {"review_candidates": data["correction_groups"]}
            if data.get("correction_groups")
            else {}
        ),
    }
    images = [base64.b64decode(item["image"]) for item in media]
    retry_delays = (5, 20)
    retries_used = 0
    routes = settings.recognition_routes
    multi = len(routes) > 1

    def recognize_model(payload, call_slot, *, required=False):
        nonlocal retries_used
        result = None
        ordered = route_order(routes)
        phase = "recognition" if required else "refinement"
        attempt_index = 0
        while True:
            ticket = None
            route = None
            dispatched = False
            try:
                with factory.begin() as db:
                    app = TelegramDiary.open(db, settings, owner, now())
                    job = db.get(Job, key)
                    row = current(app, job, attempt)
                    if not row:
                        return None
                    if multi:
                        # Claim only an eligible route; do not use a blocked one
                        # just to maintain the target distribution.
                        while ordered:
                            candidate = ordered.pop(0)
                            ticket = ROUTE_CIRCUIT.acquire(candidate)
                            if ticket:
                                route = candidate
                                break
                        if route is None:
                            return result or Outcome(
                                None,
                                {"result": "error", "failure_reason": "routes_unavailable"},
                                retry=True,
                            )
                    elif ordered:
                        route = ordered[0]
                    routing = {
                        "provider": route.name if route else "polza",
                        "model": route.model if route else None,
                        "phase": phase,
                        "attempt_role": "primary" if attempt_index == 0 else "fallback",
                        "route_attempt": attempt_index + 1,
                    }
                    if not prepare_model_call(
                        app, job, "mini_food", attempt=call_slot, routing=routing
                    ):
                        if required and result is None:
                            fail(app, job, row, "Лимит обработки исчерпан. Попробуйте позже.")
                        return result
                    # Bound the worker lease around each network call, including
                    # a possible refinement and retry after catalogue lookups.
                    job.due = app.now + timedelta(minutes=3)
                dispatched = True
                # The single legacy Polza route keeps its existing API and
                # retry behaviour, including the offline validation hooks.
                if route is None or route.name == "polza":
                    result = polza(settings, "mini_food", payload, image=images)
                else:
                    result = chat_completion(route, "mini_food", payload, image=images)
            except BaseException:
                if ticket and dispatched:
                    ROUTE_CIRCUIT.finish(ticket, None)
                raise
            finally:
                # Quota denial can return before dispatch. Release the trial
                # so the route never remains permanently half-open.
                if ticket and not dispatched:
                    ROUTE_CIRCUIT.finish(ticket, None)
            route_failure = (
                result.retry
                or result.metrics.get("http_status") in (401, 402, 403, 404)
                or result.metrics.get("failure_reason") == "invalid_response"
            )
            if ticket:
                ROUTE_CIRCUIT.finish(
                    ticket,
                    True if result.value else False if route_failure else None,
                )
            with factory.begin() as db:
                record_model_result(db, key, call_slot, result, now())
                app = TelegramDiary.open(db, settings, owner, now())
                job = db.get(Job, key)
                if not current(app, job, attempt):
                    return None
                job.due = app.now + timedelta(minutes=3)
            can_retry = route_failure if multi else result.retry
            if result.value or not can_retry or retries_used >= len(retry_delays):
                return result
            if multi and not ordered:
                return result
            delay = retry_delays[retries_used]
            call_slot = slot + 3 + retries_used
            retries_used += 1
            attempt_index += 1
            # A different healthy route does not need the same-provider
            # backoff. Preserve it when there is only one configured route.
            if not multi:
                sleep(delay)

    result = recognize_model(payload, slot + 1, required=True)
    if result is None:
        return
    barcode_only = bool(media and result.value and result.value.barcode_only)
    # A successful optical scan does not need another lookup. If it failed
    # on any photo, use only checksum-valid digits transcribed by the model.
    if result.value and any(not item.get("barcode") for item in media):
        previous_count = len(labels)
        for code in result.value.visible_barcodes:
            lookup(code)
        if len(labels) > previous_count:
            refined = recognize_model(
                {**payload, "catalogue": catalogue(), "known_barcodes": list(barcodes.values())},
                slot + 2,
            )
            if refined and refined.value:
                result = refined
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not job or not (row := current(app, job, attempt)):
            return
        initial = not (
            data.get("items")
            or data.get("pending")
            or data.get("candidate_hint")
            or data.get("correction_groups")
        )
        if (
            media
            and (
                not labels
                or (barcode_only and all(missing_label_name(label.name) for label in labels))
            )
            and (
                barcode_only
                or (
                    barcodes
                    and result.value
                    and all(
                        candidate.kind == "unsupported"
                        or (
                            candidate.kind == "clarify"
                            and not candidate.foods
                            and candidate.clarification in ("food", "label")
                        )
                        for candidate in result.value.candidates
                    )
                )
            )
        ):
            message = (
                "Не удалось найти продукт по штрихкоду."
                if barcodes
                else "Не удалось распознать штрихкод."
            )
            fail(app, job, row, message + " Сфотографируйте этикетку с пищевой ценностью.")
            return
        try:
            # A bare barcode cannot justify invented nutritional evidence.
            value = (
                preserve_catalogue(result.value, labels, only_catalogue=barcode_only)
                if initial and labels
                else result.value
            )
        except (ValueError, RuleError):
            fail(app, job, row, "Разделите список продуктов на несколько записей.")
            return
        if not value:
            message = (
                "Ответ получился слишком длинным. Разделите фото или список на несколько записей."
                if result.metrics.get("result") == "output_limit"
                else "Распознавание заняло слишком много времени. Повторите попытку."
                if result.metrics.get("failure_reason") == "timeout"
                else "Сервис распознавания временно недоступен. Повторите попытку."
                if result.retry or result.metrics.get("http_status") in (401, 402, 403, 404)
                else "Не удалось распознать еду. Попробуйте ещё раз или заполните вручную."
            )
            fail(app, job, row, message)
            return
        try:
            with db.begin_nested():
                if data.get("correction_groups"):
                    refs = {group["id"]: group for group in data["correction_groups"]}
                    candidates = [
                        protected_correction(candidate, refs.get(candidate.candidate_ref), text)
                        for candidate in value.candidates
                    ]
                    returned = [candidate.candidate_ref for candidate in candidates]
                    if (
                        not all(ref == "new" or ref in refs for ref in returned)
                        or len({ref for ref in returned if ref != "new"})
                        != sum(ref != "new" for ref in returned)
                        or len(refs) + returned.count("new") > 25
                        or any(c.kind == "unsupported" for c in candidates)
                    ):
                        answer = next(
                            (c.answer for c in candidates if c.kind == "unsupported" and c.answer),
                            None,
                        )
                        raise RuleError(
                            answer or "Уточните, какое блюдо нужно изменить. Данные сохранены."
                        )
                    from nutrium.recognition import RecognitionDrafts

                    staged = RecognitionDrafts()
                    for candidate in candidates:
                        ref = refs.get(candidate.candidate_ref)
                        target = (
                            (row if ref["id"] == row.id else open_draft(app, ref)) if ref else None
                        )
                        if target is None and (
                            candidate.kind not in ("food", "label", "clarify")
                            or len(candidate.foods) > 1
                        ):
                            raise RuleError("Уточните, какое блюдо нужно добавить.")
                        part = update_food_drafts(
                            app,
                            MiniFoodRecognition(candidates=[candidate]),
                            text=text,
                            default_day=target.data["day"] if target else data["day"],
                            calendar_today=calendar_today,
                            draft=target,
                            reservation=data["reservation"],
                            keep_invalid_days=True,
                            fresh_label_evidence=bool(data.get("media")),
                        )
                        if len(part.drafts) != 1 or (target and part.drafts[0].id != target.id):
                            raise RuleError("Уточните, какое блюдо нужно изменить.")
                        staged.drafts.extend(part.drafts)
                        staged.issues.extend(part.issues)
                    if row.id not in returned:
                        app.edit_draft(
                            row,
                            processing=False,
                            input_text=None,
                            media=[],
                            audio=None,
                            error=None,
                            correction_groups=[],
                        )
                else:
                    staged = update_food_drafts(
                        app,
                        value,
                        text=text,
                        default_day=data["day"],
                        calendar_today=calendar_today,
                        draft=row,
                        reservation=data["reservation"],
                        keep_invalid_days=True,
                        fresh_label_evidence=bool(data.get("media")),
                    )
                if staged.issues:
                    raise RuleError("Уточните даты записей и попробуйте снова.")
                source = app.record("mini_source", data["reservation"])
                if source:
                    source.created = app.now
                    if (
                        not data.get("candidate_hint")
                        and not data.get("items")
                        and not data.get("pending")
                    ):
                        source.data = {**source.data, "text": text[:5400]}
                for draft in staged.drafts:
                    app.edit_draft(
                        draft,
                        mini=True,
                        template=bool(data.get("template")),
                        workflow=data["reservation"],
                        origin_day=data.get("origin_day") or data["day"],
                        meal_started=data.get("meal_started") or row.updated.isoformat(),
                        media=[],
                        audio=None,
                        input_text=None,
                        error=None,
                        manual_input=None,
                        correction_groups=[],
                        items=[flat(item) for item in draft.data.get("items", [])],
                    )
                if any(c.kind == "unsupported" for c in value.candidates):
                    app.edit_draft(
                        staged.drafts[0],
                        issues=["Часть описания не относится к записи еды. Проверьте блюда."],
                    )
        except RuleError as error:
            fail(app, job, row, str(error))
            return
        job.status, job.data = "done", {}


def run_voice(factory, settings, owner, key):
    """Transcribe before food recognition; provider accounting is independent of food quota."""
    now = lambda: datetime.now(UTC)
    with factory.begin() as db:
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if not app or not job or job.status != "running":
            return
        attempt = job.attempts
        if not prepare_model_call(app, job, "voice"):
            job.status, job.data = (
                "failed",
                {"error": "Лимит обработки исчерпан. Попробуйте позже."},
            )
            return
        audio = base64.b64decode(job.data["audio"])
    result = transcribe(settings, audio)
    with factory.begin() as db:
        record_model_result(db, key, attempt, result, now())
        app = TelegramDiary.open(db, settings, owner, now())
        job = db.get(Job, key)
        if (
            not app
            or not job
            or job.status != "running"
            or job.attempts != attempt
            or job.generation != app.account.generation
        ):
            return
        if result.value:
            job.status, job.data = "done", {"text": str(result.value)}
        else:
            job.status, job.data = (
                "failed",
                {"error": "Не удалось распознать голос. Попробуйте текстом."},
            )
