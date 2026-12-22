"""Small two-plate cloud silhouettes and weather stamps for Spectra 6."""

from math import cos, pi, sin

from PIL import Image, ImageDraw

from paperboard.renderer.fonts import BLACK, BLUE, RED, WHITE, YELLOW, Draw, Ink


def weather_kind(code: object, condition: str = "") -> str:
    if isinstance(code, int):
        if code == 0:
            return "clear"
        if code in (1, 2):
            return "partly cloudy"
        if code == 3:
            return "overcast"
        if 45 <= code <= 48:
            return "fog"
        if 51 <= code <= 67 or 80 <= code <= 82:
            return "rain"
        if 71 <= code <= 77 or 85 <= code <= 86:
            return "snow"
        if 95 <= code <= 99:
            return "thunderstorm"
    name = condition.lower().replace("_", " ")
    return {
        "sunny": "clear",
        "clear sky": "clear",
        "cloudy": "overcast",
        "drizzle": "rain",
        "showers": "rain",
        "snow showers": "snow",
    }.get(name, name)


def sparkle(d: Draw, x: int, y: int, r: int, ink: Ink) -> None:
    s = r // 3
    points = [(0, -r), (s, -s), (r, 0), (s, s), (0, r), (-s, s), (-r, 0), (-s, -s)]
    d.polygon([(x + i, y + j) for i, j in points], ink, BLACK if ink == YELLOW else ink)


def _sun(d: Draw, x: int, y: int, r: int) -> None:
    for i in range(12):
        a = i * pi / 6
        points = [
            (round(x + r * length * cos(a + t)), round(y + r * length * sin(a + t)))
            for length, t in ((1.16, -0.18), (1.74, -0.07), (1.74, 0.07), (1.16, 0.18))
        ]
        d.polygon(points, RED if i % 2 else YELLOW, BLACK, 2)
    d.ellipse((x - r, y - r, x + r, y + r), YELLOW, BLACK, 3)


def _moon(d: Draw) -> None:
    d.ellipse((5, 10, 71, 76), YELLOW, BLACK, 3)
    d.ellipse((26, -6, 89, 57), WHITE)
    d.arc((26, -6, 89, 57), 67, 208, BLACK, 3)
    sparkle(d, 48, 26, 11, BLUE)
    sparkle(d, 70, 13, 9, YELLOW)
    sparkle(d, 69, 41, 6, BLUE)


def _cloud(d: Draw, x: int, y: int, width: int, shadow: bool = False) -> None:
    # Paint the union in layers so the three lobes share one continuous contour.
    r = width // 5
    if shadow:
        d.rounded_rectangle((x + 5, y - 20, x + width + 2, y + 5), 13, BLUE)
    for inset, ink in ((0, BLACK), (3, WHITE)):
        for cx, cy, radius in ((r, -r, r), (r * 2, -2 * r, r + 5), (width - r - 2, -r - 2, r + 2)):
            a, b, s = x + cx, y + cy, radius - inset
            d.ellipse((a - s, b - s, a + s, b + s), ink)
        d.rectangle((x + r, y - r - 2, x + width - r - 2, y - inset), ink)


def _precipitation(d: Draw, kind: str) -> None:
    if kind == "fog":
        for x, y in ((7, 64), (19, 73)):
            d.rounded_rectangle((x, y, x + 57, y + 4), 2, BLUE)
    elif kind == "snow":
        for x, y in ((18, 65), (42, 73), (66, 65)):
            for dx, dy in ((0, 9), (8, 5), (8, -5)):
                d.line((x - dx, y - dy, x + dx, y + dy), BLUE, 3)
    else:
        storm = kind == "thunderstorm"
        for x in (18, 68) if storm else (18, 35, 52, 69):
            y = 56 + (x % 2) * 8
            d.polygon([(x + 7, y), (x + 3, y + 12), (x - 5, y + 9)], BLUE)
            d.ellipse((x - 6, y + 7, x + 3, y + 16), BLUE)
        if storm:
            bolt = [(41, 39), (56, 39), (45, 55), (56, 55), (30, 82), (37, 62), (27, 62)]
            d.polygon(bolt, YELLOW, RED, 3)
            d.line([*bolt, bolt[0]], BLACK, 2)


def weather_icon(kind: str, night: bool) -> Image.Image:
    image = Image.new("RGB", (84, 84), WHITE)
    draw = ImageDraw.Draw(image)
    if kind == "clear":
        if night:
            _moon(draw)
        else:
            _sun(draw, 42, 42, 23)
    elif kind == "partly cloudy":
        _sun(draw, 32, 32, 17)
        _cloud(draw, 13, 73, 66, True)
    elif kind in ("overcast", "fog"):
        offset = 0 if kind == "fog" else 13
        _cloud(draw, 2, 39 + offset, 54)
        _cloud(draw, 16, 57 + offset, 63, kind == "overcast")
    elif kind in ("snow", "rain", "thunderstorm"):
        _cloud(draw, 7, 52, 70)
    if kind in ("snow", "rain", "thunderstorm", "fog"):
        _precipitation(draw, kind)
    return image
