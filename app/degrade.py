"""Damage SYNTHETIC documents the way real life does, so we can test how the pipeline copes.

Real uploads are phone photos taken in a hurry: blurry, tilted, dark, grainy, cropped, glared,
or fax-like. We cannot put real borrowers' documents in a public repository, so instead we take our
FAKE sample documents (app/sample_documents.py) and damage them on purpose, at three levels:

    1 = mild      (a careless but acceptable photo; the right answer is still expected)
    2 = moderate  (a poor photo; either read correctly or flagged for a human)
    3 = severe    (a bad photo; must be flagged or declared unreadable, never trusted)

Everything is repeatable: the "random" choices come from a seed built from the document type, the
kind of damage and the severity, so the same call always produces the same bytes.

Also here: BROKEN FILES (truncated, zero bytes, password-protected, wrong extension, blank page, ...).
Nothing in this file uses real data.
"""

import io
import random
import zlib

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFilter

from app.sample_documents import make_page_image

SEVERITIES = {1: "mild", 2: "moderate", 3: "severe"}
SEED = 20261220  # change it and every damaged document changes; keep it fixed for repeatable reports

DAMAGE_KINDS = [
    "blur",
    "rotation",
    "perspective",
    "noise",
    "jpeg",
    "low_resolution",
    "shadow",
    "glare",
    "cropping",
    "fax",
]


def _rng(doc_type: str, kind: str, severity: int) -> tuple[random.Random, np.random.Generator]:
    key = f"{SEED}|{doc_type}|{kind}|{severity}"
    return random.Random(key), np.random.default_rng(zlib.crc32(key.encode()))


# --------------------------------------------------------------------------- one function per damage
def _blur(image, level, rng, nprng):
    radius = {1: 1.2, 2: 2.8, 3: 6.0}[level]
    return image.filter(ImageFilter.GaussianBlur(radius))


def _rotation(image, level, rng, nprng):
    angle = {1: 2.0, 2: 8.0, 3: 30.0}[level] * rng.choice([-1, 1])
    return image.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))


def _find_coefficients(output_corners, input_corners):
    """Numbers PIL needs to warp a picture so that `output_corners` come from `input_corners`."""
    rows = []
    for (x, y), (u, v) in zip(output_corners, input_corners):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    target = np.array(input_corners, dtype=np.float64).reshape(8)
    solution, *_ = np.linalg.lstsq(np.array(rows, dtype=np.float64), target, rcond=None)
    return solution.tolist()


def _perspective(image, level, rng, nprng):
    """Photographed from the side: one edge looks shorter than the other."""
    w, h = image.size
    shift = {1: 0.02, 2: 0.10, 3: 0.28}[level]
    dx, dy = shift * w, shift * h
    # Where the page's corners end up in the output (a trapezoid) ...
    squeezed = [(dx, dy * 0.5), (w - dx * 0.3, 0), (w, h), (0, h - dy)]
    flat = [(0, 0), (w, 0), (w, h), (0, h)]
    coefficients = _find_coefficients(squeezed, flat)
    return image.transform((w, h), Image.PERSPECTIVE, coefficients, Image.BICUBIC, fillcolor=(255, 255, 255))


def _noise(image, level, rng, nprng):
    sigma = {1: 10.0, 2: 25.0, 3: 60.0}[level]
    array = np.asarray(image, dtype=np.float32)
    noisy = array + nprng.normal(0, sigma, array.shape[:2])[:, :, None]
    return Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8), "RGB")


def _jpeg(image, level, rng, nprng):
    quality = {1: 45, 2: 15, 3: 4}[level]
    for _ in range(2):  # saved and re-saved, like a picture forwarded through chat apps
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=quality)
        image = Image.open(io.BytesIO(buffer.getvalue())).convert("RGB")
    return image


def _low_resolution(image, level, rng, nprng):
    width = {1: 850, 2: 470, 3: 200}[level]
    return image.resize((width, round(image.height * width / image.width)), Image.BOX)


def _shadow(image, level, rng, nprng):
    """A shadow across part of the page (a hand, a phone, a window frame)."""
    factor = {1: 0.85, 2: 0.55, 3: 0.28}[level]
    w, h = image.size
    xs = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    gradient = np.clip((xs + ys * 0.6 - 0.55) * 3.0, 0, 1)  # 0 = lit, 1 = in shadow
    multiplier = 1.0 - gradient * (1.0 - factor)
    return Image.fromarray(np.clip(np.asarray(image, dtype=np.float32) * multiplier[:, :, None], 0, 255).astype(np.uint8), "RGB")


def _glare(image, level, rng, nprng):
    """A bright reflection of a lamp: washes out the text under it."""
    strength = {1: 0.45, 2: 0.8, 3: 1.0}[level]
    size = {1: 0.10, 2: 0.2, 3: 0.34}[level]
    w, h = image.size
    cx, cy = w * rng.uniform(0.3, 0.7), h * rng.uniform(0.1, 0.3)  # over the text area
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    distance = ((xs - cx) / (size * w)) ** 2 + ((ys - cy) / (size * w * 0.6)) ** 2
    blob = np.clip(1.0 - distance, 0, 1) * strength
    array = np.asarray(image, dtype=np.float32)
    mixed = array + (255.0 - array) * blob[:, :, None]
    return Image.fromarray(np.clip(mixed, 0, 255).astype(np.uint8), "RGB")


def _cropping(image, level, rng, nprng):
    """Part of the page is outside the photo (taken too close, or cut off while scanning)."""
    fraction = {1: 0.03, 2: 0.12, 3: 0.30}[level]
    w, h = image.size
    return image.crop((round(w * fraction), round(h * fraction * 0.8), round(w * (1 - fraction * 0.3)), h))


def _fax(image, level, rng, nprng):
    """Black and white only, low resolution, with streaks: an old fax machine."""
    scale = {1: 0.75, 2: 0.5, 3: 0.3}[level]
    small = image.convert("L").resize((round(image.width * scale), round(image.height * scale)), Image.BOX)
    array = np.asarray(small, dtype=np.float32)
    threshold = {1: 150, 2: 175, 3: 200}[level]
    page = np.where(array > threshold, 255, 0).astype(np.uint8)
    if level >= 2:  # horizontal streaks where the sensor skipped
        for row in nprng.choice(page.shape[0], size=page.shape[0] // {2: 40, 3: 12}[level], replace=False):
            page[row, :] = 0 if nprng.random() < 0.5 else 255
    return Image.fromarray(page, "L").convert("RGB")


DAMAGERS = {
    "blur": _blur,
    "rotation": _rotation,
    "perspective": _perspective,
    "noise": _noise,
    "jpeg": _jpeg,
    "low_resolution": _low_resolution,
    "shadow": _shadow,
    "glare": _glare,
    "cropping": _cropping,
    "fax": _fax,
}


# --------------------------------------------------------------------------- public helpers
def encode(image: Image.Image, fmt: str = "PNG", exif_orientation: int | None = None) -> tuple[bytes, str]:
    """Picture -> (file bytes, content type)."""
    buffer = io.BytesIO()
    if fmt == "JPEG":
        exif = Image.Exif()
        if exif_orientation:
            exif[0x0112] = exif_orientation  # the "this photo was taken sideways" note
        image.convert("RGB").save(buffer, format="JPEG", quality=90, exif=exif)
        return buffer.getvalue(), "image/jpeg"
    image.save(buffer, format="PNG")
    return buffer.getvalue(), "image/png"


def damaged_document(doc_type: str, kind: str, severity: int) -> tuple[bytes, str]:
    """A fake `doc_type` document, damaged in the given way at the given level. Repeatable."""
    rng, nprng = _rng(doc_type, kind, severity)
    page = make_page_image(doc_type, dpi=150).convert("RGB")
    damaged = DAMAGERS[kind](page, severity, rng, nprng).convert("RGB")
    return encode(damaged, "JPEG" if kind == "jpeg" else "PNG")


def turned_document(doc_type: str, degrees: int, via_exif: bool = False) -> tuple[bytes, str]:
    """The page turned a quarter/half turn.

    degrees: 90, 180 or 270 (how far the page appears turned counter-clockwise).
    via_exif=True: the pixels are left upright but a hidden EXIF note says "rotate me", which is how
    phones usually store a sideways photo; the pipeline must honour the note.
    """
    page = make_page_image(doc_type, dpi=150).convert("RGB")
    if via_exif:
        # EXIF orientation values: 6 = "rotate 90 clockwise to display" (photo stored turned counter-clockwise),
        # 3 = 180, 8 = "rotate 90 counter-clockwise to display".
        value, stored = {90: (6, page.rotate(90, expand=True)), 180: (3, page.rotate(180)), 270: (8, page.rotate(270, expand=True))}[degrees]
        return encode(stored, "JPEG", exif_orientation=value)
    return encode(page.rotate(degrees, expand=True), "PNG")


def as_scanned_pdf(picture_bytes: bytes) -> bytes:
    """Wrap a picture in a PDF with no text layer (what a flatbed scanner produces)."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=picture_bytes)
    try:
        return document.tobytes()
    finally:
        document.close()


# --------------------------------------------------------------------------- broken files
def broken_files(doc_type: str) -> dict[str, tuple[bytes, str, str]]:
    """name -> (bytes, declared content type, what must happen: "must_flag" or "readable").

    "readable": a sensible reader recovers from it (the file is just mislabelled).
    "must_flag": nothing trustworthy can come out, so a human must be told.
    """
    from app.sample_documents import make_pdf, make_png

    good_pdf, good_png = make_pdf(doc_type), make_png(doc_type)

    locked = pymupdf.open()
    locked.new_page().insert_text((60, 90), "Gross pay: $4,200.00 " * 3, fontsize=14)
    password_pdf = locked.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    locked.close()

    blank = pymupdf.open()
    blank.new_page()
    blank_pdf = blank.tobytes()
    blank.close()
    blank_png, _ = encode(Image.new("RGB", (1240, 1754), (255, 255, 255)))

    return {
        "zero_byte_pdf": (b"", "application/pdf", "must_flag"),
        "zero_byte_png": (b"", "image/png", "must_flag"),
        "truncated_pdf": (good_pdf[: len(good_pdf) // 3], "application/pdf", "must_flag"),
        "truncated_png": (good_png[: len(good_png) // 4], "image/png", "must_flag"),
        "garbage_with_pdf_header": (b"%PDF-1.4\n" + bytes(random.Random(SEED).randrange(256) for _ in range(500)), "application/pdf", "must_flag"),
        "random_bytes": (bytes(random.Random(SEED).randrange(256) for _ in range(2000)), "application/pdf", "must_flag"),
        "password_protected_pdf": (password_pdf, "application/pdf", "must_flag"),
        "blank_pdf_page": (blank_pdf, "application/pdf", "must_flag"),
        "blank_png_page": (blank_png, "image/png", "must_flag"),
        # Mislabelled but intact: the content is sniffed, so these ARE readable.
        "png_labelled_as_pdf": (good_png, "application/pdf", "readable"),
        "pdf_labelled_as_png": (good_pdf, "image/png", "readable"),
    }
