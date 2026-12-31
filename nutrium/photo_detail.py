"""Find a small sideways block of dark print on light paper, if clearly present."""

from io import BytesIO

from PIL import Image, ImageChops, ImageFilter, ImageOps

_TILE = 20


def _blocks(ink):
    # Connected tiles containing roughly 5–40% ink. Reject isolated accents and
    # large solid objects before doing the more expensive line alignment.
    tiles = ink.reduce(_TILE)
    active = {
        (x, y)
        for x in range(tiles.width)
        for y in range(tiles.height)
        if 14 <= tiles.getpixel((x, y)) <= 100
    }
    while active:
        block = [active.pop()]
        for x, y in block:
            for pt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if pt in active:
                    block.append(pt)
                    active.remove(pt)
        if len(block) < 40:
            continue
        xs, ys = zip(*block)
        box = min(xs) * _TILE, min(ys) * _TILE, (max(xs) + 1) * _TILE, (max(ys) + 1) * _TILE
        w, h = box[2] - box[0], box[3] - box[1]
        if min(w, h) >= 120 and max(w, h) <= 800 and len(block) * _TILE**2 >= 0.35 * w * h:
            yield len(block), box


def _line_angle(region):
    # Concentrated rows of ink separate text lines from background. Compare
    # horizontal and sideways orientations, allowing some camera tilt.
    def score(angle):
        rotated = region.rotate(angle, expand=True)
        rows = rotated.resize((1, rotated.height), Image.Resampling.BOX)
        return sum(i * i * c for i, c in enumerate(rows.histogram())) * rotated.width**2

    scores = {a: score(a) for base in (0, -90) for a in range(base - 12, base + 13, 2)}
    best = max(scores, key=scores.get)
    if abs(best) < 45:
        return None
    best = max((best - 1, best, best + 1), key=score)
    if score(best) < 1.4 * sum(scores.values()) / len(scores):
        return None
    return best


def _detect(image):
    gray = image.convert("L")
    gray.thumbnail((1600, 1600))
    paper = gray.filter(ImageFilter.BoxBlur(5))
    ink = ImageChops.subtract(paper, gray).point(lambda v: 255 if v > 24 else 0)
    ink = ImageChops.darker(ink, paper.point(lambda v: 255 if v > 150 else 0))
    candidates = []
    for _, box in sorted(_blocks(ink), reverse=True)[:4]:
        angle = _line_angle(ink.crop(box))
        if angle is not None:
            candidates.append((box, angle))
    if not candidates:
        return None
    # Join overlapping pieces of the dominant label only.
    (left, top, right, bottom), angle = candidates[0]
    for (x, y, u, v), other in candidates[1:]:
        if abs(angle - other) <= 4 and x < right and u > left and y < bottom and v > top:
            left, top, right, bottom = min(x, left), min(y, top), max(right, u), max(bottom, v)
    if (right - left) * (bottom - top) > 0.25 * gray.width * gray.height:
        return None
    # Left-aligned text tends to have more ink on its starting side.
    halves = ink.crop((left, top, right, bottom)).resize((1, 2), Image.Resampling.BOX)
    first, last = halves.getpixel((0, 0)), halves.getpixel((0, 1))
    if abs(first - last) < 0.06 * (first + last):
        return None
    if first > last:
        angle += 180
    scale = image.width / gray.width
    box = tuple(round(z * scale) for z in (left - 15, top - 15, right + 15, bottom + 15))
    if max(box[2] - box[0], box[3] - box[1]) > 1200:
        return None
    return box, angle


def sideways_detail(raw: bytes) -> bytes | None:
    """Optional second view, derived only from a normalized food photo."""
    try:
        with Image.open(BytesIO(raw)) as image:
            found = _detect(image)
            if not found:
                return None
            box, angle = found
            region = image.crop(box).convert("L")
        factor = min(3, 1800 / max(region.size))
        region = region.resize(
            tuple(round(d * factor) for d in region.size), Image.Resampling.LANCZOS
        )
        region = region.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        region = ImageOps.autocontrast(region, cutoff=(3, 8)).filter(
            ImageFilter.UnsharpMask(2, 120, 4)
        )
        data = BytesIO()
        region.save(data, "JPEG", quality=94)
        return data.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
