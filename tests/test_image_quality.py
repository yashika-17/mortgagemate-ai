"""Quality measurements and picture cleaning (Sprint 6.5). No OCR program needed: this is only arithmetic on pictures."""

import io

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app import degrade
from app import image_cleaning as clean
from app.image_quality import estimate_skew, measure
from app.sample_documents import make_page_image


@pytest.fixture(scope="module")
def page():
    return make_page_image("pay_stub", dpi=150).convert("RGB")


def codes(image) -> set[str]:
    return {issue.code for issue in measure(image).issues}


def test_a_clean_page_has_no_issues(page):
    metrics = measure(page)
    assert metrics.issues == []
    assert metrics.sharpness > 0.6
    assert metrics.noise < 2
    assert metrics.ink_ratio > 0.002


def test_a_white_page_is_blank_and_fatal():
    issues = measure(Image.new("RGB", (1240, 1754), "white")).issues
    assert [(i.code, i.severity) for i in issues] == [("blank", "fatal")]


def test_a_page_with_only_a_speck_of_dust_is_still_blank():
    image = Image.new("RGB", (1240, 1754), "white")
    image.putpixel((600, 800), (0, 0, 0))
    assert "blank" in codes(image)


def test_blur_is_measured_and_strong_blur_is_fatal(page):
    mild = measure(page.filter(ImageFilter.GaussianBlur(1.2)))
    strong = measure(page.filter(ImageFilter.GaussianBlur(6)))
    assert mild.sharpness > strong.sharpness
    assert "blurry" not in {i.code for i in mild.issues}
    blurry = [i for i in strong.issues if i.code == "blurry"]
    assert blurry and blurry[0].severity == "fatal"
    assert "re-photograph in good light" in blurry[0].message


def test_a_dark_photo_is_fatal(page):
    dark = Image.fromarray((np.asarray(page, dtype=np.float32) * 0.3).astype(np.uint8))
    issues = {i.code: i for i in measure(dark).issues}
    assert issues["too_dark"].severity == "fatal"
    assert "good light" in issues["too_dark"].message


def test_a_faded_overexposed_photo_is_flagged(page):
    pale = Image.fromarray((np.asarray(page, dtype=np.float32) * 0.2 + 200).astype(np.uint8))
    assert "washed_out" in codes(pale)


def test_low_resolution_is_flagged_and_tiny_is_fatal(page):
    small = page.resize((600, round(page.height * 600 / page.width)))  # 849 pixels on the long side
    tiny = page.resize((300, round(page.height * 300 / page.width)))
    severity = {i.code: i.severity for i in measure(small).issues}
    assert severity["low_resolution"] == "major"
    assert {i.code: i.severity for i in measure(tiny).issues}["low_resolution"] == "fatal"


def test_noise_is_measured(page):
    rng = np.random.default_rng(1)
    noisy = np.asarray(page, dtype=np.float32) + rng.normal(0, 40, (page.height, page.width))[:, :, None]
    metrics = measure(Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8)))
    assert metrics.noise > 14  # noise on white paper is clipped at white, so this reads lower than the 40 added
    assert "noisy" in {i.code for i in metrics.issues}


@pytest.mark.parametrize("angle", [-10, -4, 3, 7])
def test_tilt_is_measured_and_can_be_undone(page, angle):
    tilted = page.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    measured, sideways = estimate_skew(clean.to_gray(tilted))
    assert not sideways
    assert abs(abs(measured) - abs(angle)) < 1.0
    straight = clean.deskew(tilted, measured)
    after, _ = estimate_skew(straight)
    assert abs(after) < 1.0


@pytest.mark.parametrize("degrees", [90, 270])
def test_a_page_turned_sideways_is_detected(page, degrees):
    assert measure(page.rotate(degrees, expand=True)).sideways


def test_an_upright_page_is_not_sideways(page):
    assert not measure(page).sideways


def test_ink_touching_the_border_means_cropped(page):
    cut = page.crop((int(page.width * 0.40), 0, page.width, page.height))  # the cut passes through the text lines
    assert "cropped" in codes(cut)


def test_a_clean_page_is_not_reported_as_cropped(page):
    assert "cropped" not in codes(page)


def test_heavy_jpeg_compression_is_reported():
    data, _ = degrade.damaged_document("pay_stub", "jpeg", 3)
    assert "compressed" in codes(clean.open_image(data))


def test_ordinary_jpeg_compression_is_not(page):
    buffer = io.BytesIO()
    page.save(buffer, "JPEG", quality=75)
    assert "compressed" not in codes(clean.open_image(buffer.getvalue()))


def test_the_summary_is_json_friendly(page):
    import json

    json.dumps(measure(page).summary())


# ---- opening pictures safely --------------------------------------------------
def test_exif_rotation_note_is_honoured(page):
    upright, _ = degrade.encode(page, "JPEG")
    turned, _ = degrade.encode(page.rotate(90, expand=True), "JPEG", exif_orientation=6)
    assert clean.open_image(upright).size == page.size
    # The turned copy is STORED sideways (its sides are swapped); the EXIF note says to turn it back.
    assert Image.open(io.BytesIO(turned)).size == (page.height, page.width)
    assert clean.open_image(turned).size == page.size


def test_a_huge_picture_is_refused_before_its_pixels_are_unpacked():
    buffer = io.BytesIO()
    Image.new("1", (9000, 9000)).save(buffer, "PNG")  # tiny file, 81 million pixels
    assert len(buffer.getvalue()) < 100_000
    with pytest.raises(clean.ImageTooLargeError):
        clean.open_image(buffer.getvalue())


def test_transparent_pictures_become_white_paper():
    rgba = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    buffer = io.BytesIO()
    rgba.save(buffer, "PNG")
    assert np.asarray(clean.open_image(buffer.getvalue())).min() == 255


# ---- the cleaning steps -------------------------------------------------------
def test_stretch_keeps_paper_white_even_when_text_is_sparse(page):
    """Regression: text covers ~1% of a page, and an autocontrast that clipped 1% turned the paper grey."""
    flat = clean.flatten_light(page)
    stretched = np.asarray(clean.stretch(flat))
    assert np.median(stretched) >= 250
    assert stretched.min() <= 20


def test_flattening_evens_out_a_shadow(page):
    xs = np.linspace(1.0, 0.35, page.width, dtype=np.float32)[None, :, None]
    shadowed = Image.fromarray((np.asarray(page, dtype=np.float32) * xs).astype(np.uint8))
    # Compare the typical paper brightness of each column (the median ignores the ink).
    before = np.median(np.asarray(clean.to_gray(shadowed)), axis=0)
    after = np.median(np.asarray(clean.flatten_light(shadowed)), axis=0)
    assert after.std() < before.std() / 4  # the paper is much more even afterwards


def test_binarize_gives_only_black_and_white(page):
    values = set(np.unique(np.asarray(clean.binarize(page))))
    assert values <= {0, 255}


def test_otsu_finds_the_gap_between_ink_and_paper():
    array = np.concatenate([np.full(1000, 30.0), np.full(9000, 220.0)])
    assert 30 <= clean.otsu_threshold(array) < 220


def test_upscale_never_exceeds_the_size_limit(page):
    big = clean.upscale(Image.new("L", (4000, 4000)), 3.0)
    assert max(big.size) <= clean.MAX_SIDE


def test_denoise_removes_isolated_speckles():
    image = Image.new("L", (50, 50), 255)
    image.putpixel((25, 25), 0)
    assert np.asarray(clean.denoise(image)).min() == 255
