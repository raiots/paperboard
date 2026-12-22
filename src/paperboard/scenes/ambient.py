"""Full-screen illustrations with stable, local-clock selection."""

from collections.abc import Mapping
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from paperboard.renderer.fonts import BLACK, BLUE, GREEN, WHITE, YELLOW, Ink, load_font
from paperboard.renderer.palette import prepare_frame

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SIZE = (600, 400)


def _clock_parts(clock: Mapping[str, Any]) -> tuple[int, int]:
    try:
        stamp = datetime.fromisoformat(str(clock.get("iso")))
    except ValueError:
        stamp = None
    try:
        hour = time.fromisoformat(str(clock.get("time"))).hour
    except ValueError:
        hour = stamp.hour if stamp else 0
    try:
        day = date.fromisoformat(str(clock.get("date"))).timetuple().tm_yday
    except ValueError:
        day = stamp.timetuple().tm_yday if stamp else 0
    return hour, day


def _landscape(night: bool) -> Image.Image:
    sky = BLUE if night else WHITE
    image = Image.new("RGB", _SIZE, sky)
    draw = ImageDraw.Draw(image)
    draw.ellipse((389, 90, 489, 190), YELLOW)
    if night:
        draw.ellipse((416, 76, 504, 164), sky)
        for x, y in [(98, 156), (246, 85), (318, 149), (527, 57), (556, 184)]:
            draw.polygon([(x, y - 6), (x + 3, y), (x, y + 6), (x - 3, y)], WHITE)
    else:
        for x, y in [(153, 156), (206, 132), (238, 164)]:
            draw.arc((x - 24, y, x, y + 20), 180, 360, BLACK, 3)
            draw.arc((x, y, x + 24, y + 20), 180, 360, BLACK, 3)
    draw.ellipse((-260, 207, 390, 524), BLACK if night else GREEN)
    draw.ellipse((160, 233, 850, 557), BLACK if night else BLUE)
    draw.rectangle((0, 290, 599, 399), sky)
    for y, width in [(307, 62), (325, 38), (340, 50), (361, 22)]:
        draw.line((439 - width, y, 439 + width, y), YELLOW if night else BLUE, 4)
    return image


def _badge(image: Image.Image, prompt: str, ink: Ink) -> None:
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    font = load_font(22, bold=True)
    left, top, right, bottom = draw.textbbox((0, 0), prompt, font)
    width = right - left
    draw.rounded_rectangle((22, 20, 82 + width, 68), 24, WHITE, BLACK, 2)
    draw.ellipse((39, 37, 53, 51), ink, BLACK)
    draw.text((64 - left, 44 - (top + bottom) // 2), prompt, BLACK, font)


class BreakScene:
    name = "break"
    description = "Hourly walking break"
    required_providers = ("clock",)
    prompt = "该休息了，走走吧"  # noqa: RUF001 - Chinese punctuation
    ink = GREEN

    def __init__(self, illustrations_dir: Path | None = None) -> None:
        self._directory = illustrations_dir or PROJECT_ROOT / "assets" / "illustrations"

    def _index(self, hour: int, day: int) -> int:
        return hour

    def _background(self, clock: Mapping[str, Any]) -> Image.Image:
        try:
            files = sorted(self._directory.glob(f"{self.name}_*.png"))
            if files:
                index = self._index(*_clock_parts(clock)) % len(files)
                with Image.open(files[index], formats=["PNG"]) as image:
                    if image.width * image.height <= 24_000_000:
                        return prepare_frame(image, _SIZE, fit="cover", dither=True)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass
        return _landscape(self.name == "rest")

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        image = self._background(data.get("clock") or {})
        _badge(image, self.prompt, self.ink)
        return image.resize(size, Image.Resampling.NEAREST)


class RestScene(BreakScene):
    name = "rest"
    description = "Off-hours rest"
    prompt = "休息中"
    ink = YELLOW

    def _index(self, hour: int, day: int) -> int:
        return day + (0 if 18 <= hour <= 23 else 1)
