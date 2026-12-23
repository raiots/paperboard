"""Local typefaces and metric-based layout for the 600 x 400 paper grid."""

import re
from functools import lru_cache
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from paperboard.renderer.palette import SPECTRA_6_COLORS

BLACK, WHITE, YELLOW, RED, BLUE, GREEN = SPECTRA_6_COLORS
type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
type Ink = tuple[int, int, int]
type Draw = ImageDraw.ImageDraw
_MAC = Path("/System/Library/Fonts")
_LINUX = Path("/usr/share/fonts")
_WENKAI = "LXGWWenKaiScreen.ttf"
_BUNDLED = Path(__file__).resolve().parents[3] / "assets/fonts" / _WENKAI


@lru_cache
def _pingfang() -> Path:
    assets = _MAC.parent / "AssetsV2/com_apple_MobileAsset_Font8"
    return next(assets.glob("*/AssetData/PingFang.ttc"), _MAC / "PingFang.ttc")


@lru_cache(maxsize=96)
def load_font(size: int, bold: bool = False, cjk: bool = True) -> Font:
    local, sys_wk = Path.home() / ".local/share/fonts", _LINUX / "truetype/lxgw-wenkai"
    w = "Bold" if bold else "Regular"
    wenkai = [
        (_BUNDLED, 0),
        (sys_wk / _WENKAI, 0),
        (local / _WENKAI, 0),
        (local / "lxgw-wenkai" / _WENKAI, 0),
        (sys_wk / "LXGWWenKai-Regular.ttf", 0),
    ]
    latin = [
        (_LINUX / f"truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf", 0),
        (_MAC / "HelveticaNeue.ttc", int(bold)),
    ]
    mixed = [
        (_LINUX / f"opentype/noto/NotoSansCJK-{w}.ttc", 2),
        (_LINUX / "opentype/noto/NotoSansCJK-Regular.ttc", 0),
        (_MAC / "PingFang.ttc", int(bold)),
        (_pingfang(), 11 if bold else 3),
        (_MAC / "Hiragino Sans GB.ttc", int(bold)),
        (_LINUX / "truetype/droid/DroidSansFallbackFull.ttf", 0),
    ]
    for path, face in wenkai + (mixed + latin if cjk else latin + mixed):
        if path.is_file():
            try:
                return ImageFont.truetype(path, size, index=face)
            except (ImportError, OSError):
                continue
    try:
        return ImageFont.load_default(size)
    except (ImportError, OSError):
        return ImageFont.load_default()


def _prefix(draw: Draw, text: str, font: Font, width: int, suffix: str = "") -> int:
    low, high = -1, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        fragment = text[:mid] + suffix
        left, _, right, _ = draw.textbbox((0, 0), fragment, font)
        if max(right - left, draw.textlength(fragment, font)) <= width:
            low = mid
        else:
            high = mid - 1
    return low


def truncate_text(draw: Draw, text: str, font: Font, max_width: int) -> str:
    line = " ".join(text.split())
    if _prefix(draw, line, font, max_width) == len(line):
        return line
    end = _prefix(draw, line, font, max_width, "…")
    return line[:end].rstrip() + "…" if end >= 0 else ""


def wrap_text(draw: Draw, text: str, font: Font, max_width: int, max_lines: int) -> list[str]:
    measure, scale = _render_face(font, getattr(font, "size", 0))
    limit = scale * max_width
    lines = []
    rest = text.strip()
    while rest and len(lines) < max_lines:
        line, _, tail = rest.partition("\n")
        line = " ".join(line.split())
        if len(lines) == max_lines - 1:
            lines.append(truncate_text(draw, line + ("…" if tail else ""), measure, limit))
            break
        end = _prefix(draw, line, measure, limit)
        if end == len(line):
            lines.append(line)
            rest = tail
        elif end <= 0:
            break
        else:
            # Preserve word boundaries unless one word exceeds the whole measure.
            if re.fullmatch(r"[\w'-]{2}", line[end - 1 : end + 1], re.ASCII):
                start = re.search(r"[\w'-]+$", line[:end], re.ASCII)
                if start and start.start():
                    end = start.start()
            lines.append(line[:end].rstrip())
            rest = (line[end:] + "\n" + tail).strip()
    return lines


def paper() -> tuple[Image.Image, Draw]:
    image = Image.new("RGB", (600, 400), WHITE)
    return image, ImageDraw.Draw(image)


@lru_cache(maxsize=96)
def _render_face(font: Font, size: int) -> tuple[Font, int]:
    if isinstance(font, ImageFont.FreeTypeFont) and size > 0:
        return font.font_variant(size=2 * size), 2
    return font, 1


def _stroke(size: int, text: str) -> int:
    if size <= 24 and text.isascii() and text.isupper():
        return 0  # Full stroke expansion closes tight cap pairs such as XT.
    return int(size >= 18) + int(size >= 48)


def bold_width(draw: Draw, text: str, size: int) -> int:
    """Measure with the same supersampled face and stroke budget used by label."""
    face, scale = _render_face(load_font(size, True, not text.isascii()), size)
    left, _, right, _ = draw.textbbox((0, 0), text, face)
    stroke = _stroke(size, text) if scale == 2 else 0
    return ceil(max(right - left, draw.textlength(text, face)) / scale) + stroke


def _threshold(line: str, size: int, bold: bool) -> int:
    if not bold:
        return 120 if line.isupper() else 110
    if size < 18:
        return 66 if line.isascii() else 94
    if not _stroke(size, line):
        return 90
    return 162 if size <= 24 and not line.isascii() else 120


def _mask(line: str, font: Font, stroke: int, threshold: int, scale: int) -> Image.Image:
    if scale == 1:
        left, top, right, bottom = font.getbbox(line)
        mask = Image.new("1", (max(1, ceil(right - left) + 4), max(1, ceil(bottom - top) + 4)))
        ImageDraw.Draw(mask).text((2 - left, 2 - top), line, 1, font)
        return mask
    left, top, right, bottom = font.getbbox(line, stroke_width=stroke)
    size = (ceil((right - left) / 2) + 6, ceil((bottom - top) / 2) + 6)
    gray = Image.new("L", (size[0] * 2, size[1] * 2))
    pen = ImageDraw.Draw(gray)
    pen.fontmode = "L"
    pen.text((6 - left, 6 - top), line, 255, font, stroke_width=stroke)
    return gray.resize(size, Image.Resampling.LANCZOS).point(lambda v: 255 * (v >= threshold), "1")


def label(
    draw: Draw,
    x: int,
    y: int,
    width: int,
    text: object,
    size: int,
    bold: bool = False,
    ink: Ink = BLACK,
    *,
    right: bool = False,
    center: bool = False,
    font: Font | None = None,
) -> None:
    """Align the visible ink vertically, independent of font ascent and bearings."""
    value = str(text)[:4096]
    face, scale = _render_face(font or load_font(size, bold, not value.isascii()), size)
    stroke = _stroke(size, value) if bold and scale == 2 else 0
    if not (line := truncate_text(draw, value, face, scale * (width - stroke))):
        return
    thr = _threshold(line, size, bold) - (12 if ink == WHITE else 0)
    mask = _mask(line, face, stroke, thr, scale)
    if bounds := mask.getbbox():
        x0, y0, x1, y1 = bounds
        anchor = (x0 + x1) // 2 if center else x1 if right else x0
        draw._image.paste(ink, (x - anchor, y - (y0 + y1) // 2), mask)


def swatch(draw: Draw, left: int, top: int) -> None:
    for i, color in enumerate((BLUE, GREEN, YELLOW, RED)):
        draw.rectangle((left + i * 12, top, left + i * 12 + 11, top + 9), color)


def masthead(draw: Draw) -> None:
    swatch(draw, 26, 22)
    draw.line((26, 93, 573, 93), BLACK, 3)
