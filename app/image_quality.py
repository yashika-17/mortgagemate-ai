"""Measure how good a picture of a document is, and say in plain words what is wrong with it.

Everything here is plain arithmetic on the picture (no AI). A picture is a grid of grey levels
(0 = black ... 255 = white). From that grid we measure:

  sharpness   how sudden the change from paper to ink is at the letter edges. Blur softens edges.
  noise       the random speckle left over after removing the large shapes (grain, bad scans).
  brightness  how light the page is, and contrast (darkest ink vs. whitest paper).
  ink amount  the fraction of dark pixels: almost none = a blank page.
  tilt        the angle of the text lines: we try many small turns and pick the one that makes the
              text lines line up best (their "row sums" become most uneven).
  orientation whether the lines run sideways (the page was photographed turned 90 degrees).
  edges       whether ink touches the picture's border, which suggests part of the page is cut off.

All measures are taken on a copy scaled to a fixed width (1000 pixels) so the numbers mean the same
thing for a phone photo and a small scan.

Each problem found becomes an `Issue` with a severity:
  info   we noticed and corrected it (e.g. a slightly tilted page); no human needed.
  major  the text may be unreliable; a person should look.
  fatal  the picture cannot be read (blank page, far too dark ...).

The numeric limits (THRESHOLDS below) were chosen by measuring synthetic damaged documents
(see docs/EVALUATION_REPORT_SYNTHETIC.md) and are deliberately cautious. They are NOT proven on
real photographs: that is listed under "known limitations".
"""

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from app import image_cleaning as clean

ANALYSIS_WIDTH = 1000

THRESHOLDS = {
    "min_long_side": 900,        # fewer pixels than this on the long side = low resolution (major)
    "fatal_long_side": 500,      # ... and below this the letters are too small to ever read
    "blur_major": 0.30,          # sharpness score below this: blurry, a person should look
    "blur_fatal": 0.22,          # ... and below this nothing can be trusted
    "noise_major": 14.0,         # grain strength (grey levels) above this: noisy
    "noise_fatal": 30.0,
    "dark_p95": 120.0,           # even the brightest 5% of pixels this dark: photographed in the dark
    "washed_contrast": 70.0,     # ink vs paper contrast below this: faded / overexposed
    "blank_ink": 0.0015,         # fewer dark pixels than this fraction: blank page
    "tilt_info": 0.5,            # degrees: below this we do not even mention it
    "tilt_major": 12.0,          # degrees: above this we cannot straighten it reliably
    "jpeg_blockiness": 1.25,     # ratio of change at 8-pixel block borders vs elsewhere; ordinary photos sit near 1.05
    "edge_ink_share": 0.25,      # share of text lines (or ink columns) running into the border that suggests cropping
}


@dataclass
class Issue:
    code: str
    severity: str   # "info", "major" or "fatal"
    message: str    # plain words, including what to do about it


@dataclass
class QualityMetrics:
    width: int
    height: int
    sharpness: float
    noise: float
    brightness: float      # median grey level
    bright_tail: float     # 95th percentile: how bright the brightest areas are
    dark_tail: float       # 0.3th percentile: how dark the darkest ink is
    ink_ratio: float
    skew_degrees: float    # + = text rises to the right; correct by turning clockwise
    sideways: bool         # text lines run vertically (page turned 90 degrees)
    edge_ink: bool
    blockiness: float = 1.0  # JPEG "blocks": 1.0 = none, higher = heavily compressed
    issues: list[Issue] = field(default_factory=list)

    def summary(self) -> dict:
        """Small JSON-safe dictionary for storing and reports."""
        return {
            "size": [self.width, self.height],
            "sharpness": round(self.sharpness, 3),
            "noise": round(self.noise, 2),
            "brightness": round(self.brightness, 1),
            "contrast": round(self.bright_tail - self.dark_tail, 1),
            "ink_ratio": round(self.ink_ratio, 4),
            "skew_degrees": round(self.skew_degrees, 2),
            "sideways": self.sideways,
            "edge_ink": self.edge_ink,
            "blockiness": round(self.blockiness, 2),
            "issues": [issue.code for issue in self.issues],
        }


def _sharpness(gray: np.ndarray, contrast: float) -> float:
    """Edge steepness relative to the ink/paper contrast: 1.0 = razor-sharp, near 0 = very blurry."""
    dx = np.abs(np.diff(gray, axis=1))[:-1, :]
    dy = np.abs(np.diff(gray, axis=0))[:, :-1]
    gradient = np.maximum(dx, dy)
    steepest = float(np.percentile(gradient, 99.5))
    return steepest / max(contrast, 1.0)


def _noise(gray: np.ndarray) -> float:
    """Immerkaer's estimate: filter away everything smooth, what is left is noise (in grey levels)."""
    center = gray[1:-1, 1:-1]
    response = (
        4 * center
        - 2 * (gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
        + (gray[:-2, :-2] + gray[:-2, 2:] + gray[2:, :-2] + gray[2:, 2:])
    )
    # The filter multiplies noise strength by 6; the median of |x| is 0.6745 x the spread.
    return float(np.median(np.abs(response)) / (0.6745 * 6.0))


def _row_unevenness(binary: np.ndarray) -> float:
    """How unevenly ink is spread over the rows: high when text lines are horizontal and tidy."""
    return float(np.var(binary.sum(axis=1)))


def estimate_skew(gray_image: Image.Image) -> tuple[float, bool]:
    """Return (tilt in degrees, sideways?). Uses a small black/white copy for speed."""
    small = clean.resize_to_width(gray_image, 500)
    array = np.asarray(small, dtype=np.float32)
    ink = array < clean.otsu_threshold(array)
    if ink.mean() < 0.001:
        return 0.0, False
    picture = Image.fromarray((ink * 255).astype(np.uint8), "L")

    def score(angle: float) -> float:
        turned = picture.rotate(angle, resample=Image.NEAREST, expand=False, fillcolor=0)
        return _row_unevenness(np.asarray(turned, dtype=np.float32) / 255.0)

    upright = score(0.0)
    sideways = score(90.0) > upright * 1.25  # turning it a quarter makes the lines much tidier

    # Coarse search every degree, then refine every quarter degree around the best.
    base = 90.0 if sideways else 0.0
    coarse = max(range(-15, 16), key=lambda a: score(base + a))
    fine = max((coarse + step * 0.25 for step in range(-4, 5)), key=lambda a: score(base + a))
    return -float(fine), sideways


def _edge_ink(ink: np.ndarray) -> bool:
    """Is ink touching the picture border? (A sign that part of the page is cut off.)

    A text page fills only part of the picture, so we ask: of the text lines (rows holding ink), what
    share run into the left or right border? And of the columns holding ink, what share reach the top
    or bottom border? A proper margin means almost none; a cut-off page means many.
    """
    band = max(2, round(0.006 * ink.shape[1]))
    rows, columns = ink.any(axis=1), ink.any(axis=0)

    def share(touching: np.ndarray, present: np.ndarray) -> float:
        return float(touching[present].mean()) if present.any() else 0.0

    sides = [
        share(ink[:, :band].any(axis=1), rows),
        share(ink[:, -band:].any(axis=1), rows),
        share(ink[:band, :].any(axis=0), columns),
        share(ink[-band:, :].any(axis=0), columns),
    ]
    return any(value > THRESHOLDS["edge_ink_share"] for value in sides)


def _blockiness(gray: np.ndarray) -> float:
    """JPEG saves a picture in 8x8 pixel squares. At a strong compression the squares stop lining up
    and show as a jump at every 8th pixel column. Ratio of the average change across those borders
    to the change everywhere else: about 1.0 for a clean picture, 1.3+ for a badly compressed one."""
    if gray.shape[1] < 64:
        return 1.0
    steps = np.abs(np.diff(gray, axis=1))
    on_border = np.arange(steps.shape[1]) % 8 == 7
    return float(steps[:, on_border].mean() / max(steps[:, ~on_border].mean(), 1e-6))


def measure(image: Image.Image) -> QualityMetrics:
    original_size = image.size
    gray_full = clean.to_gray(image)
    gray_small = clean.resize_to_width(gray_full, ANALYSIS_WIDTH)
    array = np.asarray(gray_small, dtype=np.float32)

    # Text covers only a few percent of a page, so the darkest ink must be read from the very bottom
    # of the brightness range (0.3%), not the 5th percentile (which is just paper).
    p5, p50, p95 = (float(v) for v in np.percentile(array, [0.3, 50, 95]))
    contrast = p95 - p5
    ink = array < clean.otsu_threshold(array) if contrast > 25 else np.zeros_like(array, dtype=bool)
    skew, sideways = estimate_skew(gray_small)

    metrics = QualityMetrics(
        width=original_size[0],
        height=original_size[1],
        sharpness=_sharpness(array, contrast),
        noise=_noise(array),
        brightness=p50,
        bright_tail=p95,
        dark_tail=p5,
        ink_ratio=float(ink.mean()),
        skew_degrees=skew,
        sideways=sideways,
        edge_ink=_edge_ink(ink),
        blockiness=_blockiness(np.asarray(gray_full, dtype=np.float32)),
    )
    metrics.issues = judge(metrics)
    return metrics


def judge(m: QualityMetrics) -> list[Issue]:
    """Turn the numbers into plain-words problems, worst first."""
    t = THRESHOLDS
    issues: list[Issue] = []
    long_side = max(m.width, m.height)

    if m.ink_ratio < t["blank_ink"]:
        return [Issue("blank", "fatal", "the page looks blank; please upload the page that has the content")]

    if m.bright_tail < t["dark_p95"]:
        issues.append(Issue("too_dark", "fatal", "image too dark, please re-photograph in good light"))
    elif m.bright_tail - m.dark_tail < t["washed_contrast"]:
        issues.append(Issue("washed_out", "major", "image too faded or overexposed, please re-scan without glare or strong flash"))

    if long_side < t["fatal_long_side"]:
        issues.append(Issue("low_resolution", "fatal", f"image resolution too low ({m.width}x{m.height}), please scan at 200 dpi or higher"))
    elif long_side < t["min_long_side"]:
        issues.append(Issue("low_resolution", "major", f"image resolution is low ({m.width}x{m.height}), please scan at 200 dpi or higher"))

    if m.sharpness < t["blur_fatal"]:
        issues.append(Issue("blurry", "fatal", "image too blurry, please re-photograph in good light and hold the camera steady"))
    elif m.sharpness < t["blur_major"]:
        issues.append(Issue("blurry", "major", "image is somewhat blurry, please re-photograph in good light and hold the camera steady"))

    if m.noise > t["noise_fatal"]:
        issues.append(Issue("noisy", "fatal", "image too grainy to read, please re-scan or re-photograph in better light"))
    elif m.noise > t["noise_major"]:
        issues.append(Issue("noisy", "major", "image is grainy, please re-scan or re-photograph in better light"))

    if abs(m.skew_degrees) > t["tilt_major"]:
        issues.append(Issue("tilted", "major", f"page is tilted about {abs(m.skew_degrees):.0f} degrees, please re-scan it straight"))
    elif abs(m.skew_degrees) >= t["tilt_info"]:
        issues.append(Issue("tilted", "info", f"page was tilted about {abs(m.skew_degrees):.1f} degrees and was straightened"))

    if m.blockiness > t["jpeg_blockiness"]:
        issues.append(Issue("compressed", "major", "image is heavily compressed (blocky), please send the original file instead of a forwarded or screenshot copy"))

    if m.sideways:
        issues.append(Issue("rotated", "info", "page was turned sideways and was rotated upright"))
    if m.edge_ink:
        issues.append(Issue("cropped", "major", "the edges of the page may be cut off, please make sure the whole page is in the picture"))

    order = {"fatal": 0, "major": 1, "info": 2}
    return sorted(issues, key=lambda issue: order[issue.severity])
