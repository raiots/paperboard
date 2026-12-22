"""Local typefaces and metric-based layout for the 600 x 400 paper grid."""

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from paperboard.renderer.palette import SPECTRA_6_COLORS

BLACK, WHITE, YELLOW, RED, BLUE, GREEN = SPECTRA_6_COLORS
type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
type Ink = tuple[int, int, int]
type Draw = ImageDraw.ImageDraw
_MAC = Path("/System/Library/Fonts")
_LINUX = Path("/usr/share/fonts")


@lru_cache
def _pingfang() -> Path:
    assets = _MAC.parent / "AssetsV2/com_apple_MobileAsset_Font8"
    return next(assets.glob("*/AssetData/PingFang.ttc"), _MAC / "PingFang.ttc")


@lru_cache(maxsize=96)
def load_font(size: int, bold: bool = False, cjk: bool = True) -> Font:
    weight = "Bold" if bold else "Regular"
    sans = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    latin = [
        (_LINUX / "truetype/dejavu" / sans, 0),
        (_MAC / "HelveticaNeue.ttc", int(bold)),
        (_LINUX / "truetype/noto/NotoSansMono-Bold.ttf", 0),
    ]
    mixed = [
        (_LINUX / f"opentype/noto/NotoSansCJK-{weight}.ttc", 2),
        (_LINUX / "opentype/noto/NotoSansCJK-Regular.ttc", 0),
        (_MAC / "PingFang.ttc", 1 if bold else 0),
        (_pingfang(), 11 if bold else 3),
        (_MAC / "Hiragino Sans GB.ttc", int(bold)),
        (_MAC / "STHeiti Medium.ttc", 1),
        (_LINUX / "truetype/droid/DroidSansFallbackFull.ttf", 0),
    ]
    for path, face in mixed + latin if cjk else latin + mixed:
        if path.is_file():
            try:
                return ImageFont.truetype(path, size, index=face)
            except OSError:
                continue
    return ImageFont.load_default(size)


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
    lines = []
    rest = text.strip()
    while rest and len(lines) < max_lines:
        line, _, tail = rest.partition("\n")
        line = " ".join(line.split())
        if len(lines) == max_lines - 1:
            lines.append(truncate_text(draw, line + ("…" if tail else ""), font, max_width))
            break
        end = _prefix(draw, line, font, max_width)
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
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    return image, draw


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
    font: Font | None = None,
) -> None:
    """Align the visible ink vertically, independent of font ascent and bearings."""
    value = str(text)[:4096]
    font = font or load_font(size, bold, not value.isascii())
    line = truncate_text(draw, value, font, width)
    lft, top, rgt, bottom = draw.textbbox((0, 0), line, font)
    draw.text((x - (rgt if right else lft), y - (top + bottom) // 2), line, ink, font)


def swatch(draw: Draw, left: int, top: int) -> None:
    for index, color in enumerate((BLUE, GREEN, YELLOW, RED)):
        x = left + index * 12
        draw.rectangle((x, top, x + 11, top + 9), color)


def masthead(draw: Draw) -> None:
    swatch(draw, 26, 22)
    draw.line((26, 93, 573, 93), BLACK, 3)
