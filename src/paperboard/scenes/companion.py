"""PaperCat, drawn on a small white tile that rests on the desk rule."""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from paperboard.renderer.fonts import BLACK, BLUE, GREEN, RED, WHITE, YELLOW, Draw, label
from paperboard.renderer.palette import prepare_frame
from paperboard.scenes.weather_art import sparkle

_SPRITE_DIR = Path(__file__).resolve().parents[3] / "assets" / "illustrations"
_SPRITE_SIZE = (116, 92)


@lru_cache(maxsize=8)
def _load_sprite(mood: str) -> Image.Image | None:
    path = _SPRITE_DIR / f"companion_{mood}.png"
    if not path.is_file():
        return None
    try:
        with Image.open(path) as raw:
            if raw.width * raw.height > 4_000_000:
                return None
            return prepare_frame(raw, _SPRITE_SIZE, fit="contain", dither=False)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _face(d: Draw, mood: str) -> None:
    hood = mood == "thunderstorm"
    if hood:
        d.ellipse((16, 15, 92, 78), YELLOW, BLACK, 3)
    else:
        for x, sign in ((25, 1), (83, -1)):
            d.polygon([(x, 51), (x, 25), (x + 5 * sign, 23), (x + 25 * sign, 40)], WHITE, BLACK, 3)
            d.polygon([(x + sign * i, j) for i, j in ((5, 30), (14, 38), (5, 43))], RED)
    d.rounded_rectangle((22, 33, 86, 73), 20, WHITE, BLACK, 3)
    if not hood:
        for x in (28, 80):
            d.ellipse((x - 1, 39, x + 1, 46), WHITE)
    for x in (48, 54, 60):
        d.rounded_rectangle((x - 1, 36, x + 1, 41 if x == 54 else 39), 1, BLACK)
    for x, sign in ((22, -1), (86, 1)):
        for y, slope in ((56, -2), (61, 2)):
            d.line((x - sign * 4, y, x + sign * 7, y + slope), BLACK, 2)
        d.ellipse((x - sign * 10 - 3, 58, x - sign * 10 + 3, 61), RED)
    _expression(d, mood)


def _expression(d: Draw, mood: str) -> None:
    if mood == "clear":
        d.line((25, 48, 83, 48), BLACK, 3)
    for x in (40, 68):
        if mood == "clear":
            d.rounded_rectangle((x - 11, 46, x + 11, 57), 5, BLUE, BLACK, 2)
            d.line((x - 6, 53, x - 3, 49), WHITE, 2)
        elif mood == "thunderstorm":
            d.ellipse((x - 5, 45, x + 5, 56), WHITE, BLACK, 2)
            d.ellipse((x - 2, 48, x + 2, 53), BLACK)
        elif mood == "sleep":
            d.arc((x - 6, 48, x + 6, 56), 5, 175, BLACK, 2)
        else:
            d.arc((x - 5, 48, x + 5, 58), 185, 355, BLACK, 2)
    if mood == "thunderstorm":
        d.ellipse((51, 59, 57, 66), BLACK)
    else:
        d.polygon([(51, 55), (57, 55), (54, 59)], BLACK)
        for x in (49, 59):
            d.arc((x - 5, 54, x + 5, 63), 0, 180, BLACK, 2)


def _umbrella(d: Draw) -> None:
    d.line((95, 16, 95, 85), BLACK, 3)
    d.arc((83, 79, 96, 91), 0, 180, BLACK, 3)
    d.line((71, 1, 71, 8), BLACK, 3)
    d.pieslice((27, 4, 115, 36), 180, 360, RED, BLACK, 2)
    d.arc((52, 6, 90, 35), 185, 266, YELLOW, 4)
    d.arc((52, 6, 90, 35), 282, 356, BLACK, 2)
    for x, y in ((13, 16), (29, 3), (105, 1), (108, 35), (10, 35)):
        d.line((x, y, x - 4, y + 8), BLUE, 3)
    d.ellipse((77, 74, 99, 85), WHITE, BLACK, 2)


def _tea(d: Draw) -> None:
    for x in (97, 105):
        d.arc((x, 44, x + 6, 53), 90, 265, BLACK, 2)
        d.arc((x, 53, x + 6, 62), 270, 85, BLACK, 2)
    d.ellipse((100, 69, 115, 85), WHITE, BLACK, 3)
    d.rounded_rectangle((82, 66, 107, 91), 6, GREEN, BLACK, 2)
    d.ellipse((82, 65, 107, 72), YELLOW, BLACK, 2)
    d.ellipse((76, 75, 88, 85), WHITE, BLACK, 2)
    d.polygon([(91, 77), (98, 77), (95, 83)], BLACK)


def _sleep(d: Draw) -> None:
    d.ellipse((45, 48, 109, 91), YELLOW, BLACK, 3)
    _face(d, "sleep")
    d.polygon([(34, 35), (53, 13), (63, 10), (87, 25), (65, 22), (73, 36)], BLUE, BLACK, 2)
    d.rounded_rectangle((32, 30, 75, 38), 4, WHITE, BLACK, 2)
    d.ellipse((80, 20, 91, 31), YELLOW, BLACK, 2)
    d.rounded_rectangle((14, 69, 100, 91), 11, YELLOW, BLACK, 3)
    d.ellipse((15, 72, 35, 90), WHITE, BLACK, 2)
    for x in (74, 82, 90):
        d.line((x, 71, x - 3, 79), BLACK, 3)
    for x, y, z, size in ((2, 40, "z", 13), (7, 24, "Z", 18), (20, 9, "z", 16)):
        label(d, x, y, 17, z, size, True, BLUE)


def companion(kind: str, night: bool) -> Image.Image:
    mood = "sleep" if night else kind if kind in ("clear", "rain", "thunderstorm") else "tea"
    if (sprite := _load_sprite(mood)) is not None:
        return sprite.copy()
    image = Image.new("RGB", _SPRITE_SIZE, WHITE)
    d = ImageDraw.Draw(image)
    d.fontmode = "1"
    if night:
        _sleep(d)
        return image
    for inset, ink in ((0, BLACK), (3, YELLOW)):
        d.arc((4 + inset, 45 + inset, 49 - inset, 89 - inset), 0, 180, ink, 12 - 2 * inset)
        d.ellipse((4 + inset, 61 + inset, 15 - inset, 72 - inset), ink)
    d.rounded_rectangle((28, 57, 80, 91), 15, WHITE, BLACK, 3)
    d.rounded_rectangle((30, 63, 78, 79), 8, RED, BLACK, 2)
    d.ellipse((49, 73, 59, 83), YELLOW, BLACK, 2)
    for x in (37, 71):
        d.rounded_rectangle((x - 9, 80, x + 9, 91), 6, WHITE, BLACK, 2)
        d.line((x, 87, x, 90), BLACK, 2)
    _face(d, kind)
    if kind == "rain":
        _umbrella(d)
    elif kind == "clear":
        sparkle(d, 99, 33, 11, YELLOW)
        sparkle(d, 14, 20, 6, BLUE)
    elif kind == "thunderstorm":
        d.polygon(
            [(99, 15), (112, 15), (104, 26), (111, 26), (94, 43), (99, 31), (92, 31)],
            YELLOW,
            BLACK,
            2,
        )
    else:
        _tea(d)
    return image
