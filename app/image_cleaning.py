"""Clean up a picture of a document so that OCR can read it better.

Each function takes a PIL image (Pillow, the Python picture library) and returns a new one.
Pictures are handled as grids of numbers with numpy: 0 is black, 255 is white.

The cleaning steps, in simple words:
  * to_gray        colour is not needed to read text, and gray is faster and more reliable.
  * flatten_light  a shadow or uneven light makes one side of the page darker. We estimate the
                   "light" by blurring heavily, then divide it out so the paper becomes evenly white.
  * stretch        make the darkest ink black and the paper white (more contrast).
  * deskew         if the page is tilted a few degrees, turn it back so the lines are horizontal.
  * denoise        remove speckles (a "median" filter replaces each pixel by the middle value of
                   its neighbours, which kills isolated dots but keeps strokes).
  * binarize       pure black and white using Otsu's method (a standard way to pick the cut-off).
  * upscale        small pictures: make them bigger so letters are tall enough to recognise.
  * sharpen        a little extra edge contrast against mild blur.
"""

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps

MAX_SIDE = 5000  # never create a picture bigger than this (protects memory)


class ImageTooLargeError(ValueError):
    """The picture has far too many pixels (a "decompression bomb": tiny file, enormous picture)."""


MAX_PIXELS = 60_000_000


def open_image(content: bytes) -> Image.Image:
    """Open picture bytes, apply the camera's rotation note (EXIF), and flatten to plain RGB/L."""
    image = Image.open(io.BytesIO(content))
    # The size is known from the file header BEFORE the pixels are unpacked: check it first, so a
    # 200-byte file that claims to be 100,000 x 100,000 pixels never gets the chance to eat memory.
    if image.width * image.height > MAX_PIXELS:
        raise ImageTooLargeError(f"{image.width}x{image.height} pixels")
    image.load()
    # Phones store "this photo was taken sideways" in a hidden note called EXIF. Honour it.
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)
    return image.convert("RGB")


def to_gray(image: Image.Image) -> Image.Image:
    return image.convert("L")


def to_array(image: Image.Image) -> np.ndarray:
    return np.asarray(to_gray(image), dtype=np.float32)


def resize_to_width(image: Image.Image, width: int) -> Image.Image:
    if image.width == width:
        return image
    height = max(1, round(image.height * width / image.width))
    return image.resize((width, height), Image.BILINEAR if width > image.width else Image.BOX)


def flatten_light(image: Image.Image) -> Image.Image:
    """Divide out uneven lighting (shadows, vignetting)."""
    gray = to_gray(image)
    radius = max(15, min(gray.size) // 20)
    light = np.asarray(gray.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32)
    # Text is darker than the light estimate; paper is about equal to it. Ratio -> evenly lit page.
    evened = np.clip(np.asarray(gray, dtype=np.float32) / np.maximum(light, 1.0) * 235.0, 0, 255)
    return Image.fromarray(evened.astype(np.uint8), "L")


def stretch(image: Image.Image) -> Image.Image:
    """Make the darkest ink black (0) and the paper white (255).

    Text covers only a small part of a page (about 1-2% of the pixels), so the usual "clip the
    darkest and lightest 1%" autocontrast would clip the paper itself and turn it grey. Instead the
    dark end is the 0.2th percentile (ink) and the light end is the 70th percentile (paper).
    """
    array = np.asarray(to_gray(image), dtype=np.float32)
    low, high = (float(v) for v in np.percentile(array, [0.2, 70]))
    if high - low < 20:  # nothing to stretch (blank or very flat): leave it alone
        return to_gray(image)
    stretched = np.clip((array - low) * (255.0 / (high - low)), 0, 255)
    return Image.fromarray(stretched.astype(np.uint8), "L")


def otsu_threshold(array: np.ndarray) -> float:
    """The grey level that best separates dark ink from light paper (Otsu's method)."""
    histogram, _ = np.histogram(array, bins=256, range=(0, 256))
    total = array.size
    sum_all = float(np.dot(np.arange(256), histogram))
    weight_back = sum_back = 0.0
    best, threshold = -1.0, 127.0
    for level in range(256):
        weight_back += histogram[level]
        if weight_back == 0:
            continue
        weight_front = total - weight_back
        if weight_front == 0:
            break
        sum_back += level * histogram[level]
        mean_back = sum_back / weight_back
        mean_front = (sum_all - sum_back) / weight_front
        between = weight_back * weight_front * (mean_back - mean_front) ** 2
        if between > best:
            best, threshold = between, level
    return threshold


def binarize(image: Image.Image) -> Image.Image:
    gray = to_gray(image)
    threshold = otsu_threshold(np.asarray(gray, dtype=np.float32))
    return gray.point(lambda value: 255 if value > threshold else 0)


def denoise(image: Image.Image) -> Image.Image:
    return to_gray(image).filter(ImageFilter.MedianFilter(3))


def sharpen(image: Image.Image) -> Image.Image:
    return to_gray(image).filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=2))


def upscale(image: Image.Image, factor: float = 2.0) -> Image.Image:
    width, height = round(image.width * factor), round(image.height * factor)
    if max(width, height) > MAX_SIDE:
        factor = MAX_SIDE / max(image.size)
        width, height = round(image.width * factor), round(image.height * factor)
    return image.resize((width, height), Image.LANCZOS)


def rotate(image: Image.Image, degrees: float) -> Image.Image:
    """Turn the picture counter-clockwise by `degrees`, filling new corners with white paper."""
    gray = to_gray(image)
    return gray.rotate(degrees, resample=Image.BICUBIC, expand=True, fillcolor=255)


def deskew(image: Image.Image, skew_degrees: float) -> Image.Image:
    """Undo a measured tilt (see image_quality.estimate_skew)."""
    if abs(skew_degrees) < 0.3:
        return to_gray(image)
    return rotate(image, -skew_degrees)


def to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
