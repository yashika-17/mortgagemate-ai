"""Read ONE page picture as reliably as we can, and be honest when we cannot.

The steps, in simple words:

  1. Open the picture (applying the phone's "this was taken sideways" note).
  2. MEASURE its quality (image_quality.py): blur, noise, light, tilt, edges, blank, size.
  3. Make several CLEANED versions (image_cleaning.py) and run OCR on them one by one:
         straightened  -> evened-out light, more contrast, tilt removed
         black-and-white -> the same, speckles removed, pure black and white
         enlarged      -> the same, twice as big and slightly sharpened
         other orientation(s) -> if the page seems turned, try the other way up
     TWO READINGS MUST AGREE. OCR can be confidently wrong: a comma read as a full stop turns
     "$3,310.00" into "3.31" while the program is still 94% sure. So we keep reading until two
     differently cleaned versions give the SAME numbers. If they never agree, the page is flagged
     for a person ("two readings disagreed"). Otherwise we keep the best-scoring text.
  4. JUDGE the result. The text is thrown away (not returned) when it looks like garbage, so nothing
     downstream can be "confident" about a misread page. Problems become plain-words issues.

OCR here means a function that takes PNG bytes and returns either plain text or an `OcrResult`
(text plus how sure the OCR program was). Tests pass in a fake one.
"""

import re
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image

from app import image_cleaning as clean
from app.image_quality import Issue, QualityMetrics, measure


class OcrUnavailableError(RuntimeError):
    """The OCR program (Tesseract) is not installed on this machine."""


@dataclass
class OcrResult:
    text: str
    confidence: float | None = None   # 0-100, the OCR program's own average confidence; None = unknown
    shaky_numbers: int = 0            # how many words containing digits were read with low confidence


OcrFunction = Callable[[bytes], "str | OcrResult"]

# Reading limits and thresholds (measured on synthetic documents; see docs/EVALUATION_REPORT_SYNTHETIC.md).
ACCEPT_CONFIDENCE = 88.0       # a version this sure is accepted without trying more
ACCEPT_WORDS = 12              # ... if it also found at least this many real words
MIN_WORDS = 6                  # fewer real words than this: nothing usable was read
GARBAGE_CONFIDENCE = 55.0      # below this the OCR program itself says "I cannot read this"
REVIEW_CONFIDENCE = 70.0       # below this a person must check the text (a safety net; two-reading agreement is the main check)
SHAKY_NUMBER_LIMIT = 0         # any low-confidence number in an amount-bearing page means "check it"


@dataclass
class PageRead:
    text: str = ""
    confidence: float | None = None
    issues: list[Issue] = field(default_factory=list)
    quality: dict = field(default_factory=dict)
    variant: str = ""
    ocr_unavailable: bool = False
    ocr_failed: bool = False
    tried: int = 0


def as_result(raw) -> OcrResult:
    """OCR functions may return a plain string (tests, simple engines) or an OcrResult."""
    return raw if isinstance(raw, OcrResult) else OcrResult(str(raw or ""))


def real_words(text: str) -> int:
    """Count tokens that look like real words or numbers (letters with a vowel, or digits).

    Garbage from a bad scan ("Tiiii eeee |||") scores near zero; a real page scores in the dozens.
    """
    # A real word has a vowel, and no letter three times in a row ("Tiiii", "eeee" are OCR noise).
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\-]{2,}", text)
             if re.search(r"[aeiouyAEIOUY]", w) and not re.search(r"(.)\1\1", w)]
    numbers = re.findall(r"\d[\d,./-]*", text)
    return len(words) + len(numbers) // 2


def _score(result: OcrResult) -> float:
    words = real_words(result.text)
    factor = 1.0 if result.confidence is None else (max(result.confidence, 0.0) / 100.0) ** 2
    return words * factor


def _usable(result: OcrResult) -> bool:
    """Is this reading good enough to be compared with another one?"""
    words = real_words(result.text)
    if result.confidence is None:
        return words >= MIN_WORDS
    return result.confidence >= GARBAGE_CONFIDENCE and words >= MIN_WORDS


def numbers_in(text: str) -> frozenset[str]:
    """Every number-like token (amounts, dates, ids) of 3+ characters, with stray punctuation trimmed.

    Two readings "agree" when they contain exactly the same numbers.
    """
    tokens = (token.strip(".,/-") for token in re.findall(r"\d[\d,./-]*", text))
    return frozenset(token for token in tokens if len(token) >= 3)


def _straightened(image: Image.Image, metrics: QualityMetrics, turn: int) -> Image.Image:
    """The page turned by `turn` degrees (0/90/180/270), evened-out light, more contrast, tilt removed."""
    base = clean.rotate(image, turn) if turn else image
    # The tilt was measured on the upright page; a turned page keeps the same tilt after the quarter-turn.
    return clean.deskew(clean.stretch(clean.flatten_light(base)), metrics.skew_degrees)


def _alternatives(first: Image.Image):
    """Other cleaned versions of the same page, used as a second opinion. Made only when asked for."""
    yield "black-and-white", clean.binarize(clean.denoise(first))
    if max(first.size) < 2400:
        yield "enlarged", clean.sharpen(clean.upscale(first, 2.0))


def read_page(content: bytes, ocr: OcrFunction) -> PageRead:
    """Read one page picture (PNG/JPEG bytes). Never raises for a bad picture."""
    try:
        image = clean.open_image(content)
    except clean.ImageTooLargeError:
        return PageRead(issues=[Issue("too_large", "fatal", "the picture is far too large to process; please upload a normal-sized scan")])
    except Exception:  # noqa: BLE001 - Pillow raises many kinds of errors on broken pictures
        return _read_undecodable(content, ocr)

    metrics = measure(image)
    page = PageRead(quality=metrics.summary(), issues=list(metrics.issues))
    if any(issue.code == "blank" for issue in metrics.issues):
        return page  # nothing to read

    failed = False

    def run(picture: Image.Image) -> OcrResult | None:
        """One OCR attempt. None means it did not work (and `failed`/`page.ocr_unavailable` say why)."""
        nonlocal failed
        try:
            result = as_result(ocr(clean.to_png_bytes(picture)))
        except OcrUnavailableError:
            page.ocr_unavailable = True
            return None
        except Exception:  # noqa: BLE001 - OCR libraries raise many kinds of errors on bad pictures
            failed = True
            return None
        page.tried += 1
        return result

    # STEP A: find the way up. Try the page as it is, then turned (the likeliest turns first).
    # A page the measurements already call hopeless (far too blurry, dark ...) gets ONE attempt only:
    # trying harder on it would be slow, and the answer is "unreadable" anyway.
    hopeless = any(issue.severity == "fatal" for issue in metrics.issues)
    turns = [90, 270, 0, 180] if metrics.sideways else [0, 180, 90, 270]
    best: OcrResult | None = None
    best_name = ""
    winner: tuple[Image.Image, OcrResult] | None = None
    for turn in turns:
        picture = _straightened(image, metrics, turn)
        result = run(picture)
        if page.ocr_unavailable:
            return page
        if result is None:
            continue
        if best is None or _score(result) > _score(best):
            best, best_name = result, "straightened" if turn == 0 else f"straightened-turned-{turn}"
        if _usable(result):
            winner = (picture, result)
            break
        if hopeless:
            break

    # STEP B: a second opinion. Re-read the winning orientation from a differently cleaned picture.
    # Two readings must give the same numbers.
    usable = [("first", winner[1])] if winner else []
    agreed: tuple | None = None
    if winner:
        for name, picture in _alternatives(winner[0]):
            result = run(picture)
            if result is None:
                continue
            if best is None or _score(result) > _score(best):
                best, best_name = result, name
            if _usable(result):
                match = next((earlier for earlier in usable if numbers_in(earlier[1].text) == numbers_in(result.text)), None)
                usable.append((name, result))
                if match:
                    agreed = (match, (name, result))
                    break

    if best is None:
        page.ocr_failed = failed
        return page  # every attempt failed

    page.ocr_failed = False  # at least one attempt worked
    if agreed:
        # Two readings gave the same numbers: keep the better-scoring one of the pair.
        best_name, best = max(agreed, key=lambda pair: _score(pair[1]))
        # A number that was shaky in the kept reading is confirmed by the other reading.
        best = OcrResult(best.text, best.confidence, shaky_numbers=0)
    page.variant = best_name
    _judge(page, best)
    if not agreed and len(usable) >= 2 and page.text:
        page.issues.append(Issue("readings_disagree", "major", "two readings of this page gave different numbers; please check every amount against the original"))
    elif not agreed and len(usable) == 1 and page.text:
        page.issues.append(Issue("unconfirmed", "major", "the numbers on this page could not be confirmed by a second reading; please check them against the original"))
    return page


def _read_undecodable(content: bytes, ocr: OcrFunction) -> PageRead:
    """The bytes are not a picture Pillow understands. Hand them to OCR once, as is, and see."""
    page = PageRead()
    try:
        result = as_result(ocr(content))
    except OcrUnavailableError:
        page.ocr_unavailable = True
        return page
    except Exception:  # noqa: BLE001
        result = OcrResult("")
    page.tried = 1
    if real_words(result.text) >= MIN_WORDS:
        page.text, page.confidence = result.text.strip(), result.confidence
    else:
        page.issues.append(Issue("unreadable_image", "fatal", "the file could not be opened as a picture; please upload a PDF, PNG or JPEG"))
    return page


def _judge(page: PageRead, best: OcrResult) -> None:
    """Decide whether the best reading is usable, and add plain-words issues."""
    words = real_words(best.text)
    page.confidence = best.confidence

    hint = next((i.message for i in page.issues if i.severity in ("fatal", "major")), None)
    garbage = words < MIN_WORDS or (best.confidence is not None and best.confidence < GARBAGE_CONFIDENCE)
    if garbage:
        # Throw the text away: a misread page must not feed anything downstream.
        page.text = ""
        message = hint or "the text could not be read from this image; please re-scan or re-photograph it"
        page.issues = [i for i in page.issues if i.severity == "info"] + [Issue("unreadable_text", "fatal", message)]
        return

    page.text = best.text.strip()
    # Quality problems that looked fatal but the page WAS readable are downgraded: a person should
    # look, but the page is not lost.
    page.issues = [Issue(i.code, "major", i.message) if i.severity == "fatal" else i for i in page.issues]

    if best.confidence is not None and best.confidence < REVIEW_CONFIDENCE:
        page.issues.append(Issue("low_confidence", "major", f"the text was read with low confidence ({best.confidence:.0f}%); please compare it with the original"))
    if best.shaky_numbers > SHAKY_NUMBER_LIMIT:
        page.issues.append(Issue("shaky_numbers", "major", "some numbers were hard to read; please check every amount against the original"))
