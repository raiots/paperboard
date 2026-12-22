"""The daily paper, with a weather stamp and four upcoming actions."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from PIL import Image

from paperboard.renderer.fonts import (
    BLACK,
    BLUE,
    GREEN,
    RED,
    WHITE,
    YELLOW,
    Draw,
    Ink,
    label,
    load_font,
    paper,
    swatch,
    wrap_text,
)
from paperboard.scenes.companion import companion
from paperboard.scenes.tasks import open_tasks
from paperboard.scenes.weather_art import weather_icon, weather_kind

type Fields = Mapping[str, Any]
_PERIODS = (
    (22, "夜间 · Night", BLACK, YELLOW),
    (18, "傍晚 · Evening", RED, WHITE),
    (14, "午后 · Afternoon", BLUE, WHITE),
    (12, "午间 · Noon", YELLOW, BLACK),
    (9, "上午 · Morning", GREEN, BLACK),
    (5, "清晨 · Morning", YELLOW, BLACK),
)


def number(value: object) -> str:
    return f"{value:.0f}" if isinstance(value, (int, float)) else "--"


def _hour(clock: Fields) -> int | None:
    hour = str(clock.get("time")).partition(":")[0]
    if hour.isdecimal() and len(hour) <= 2 and int(hour) < 24:
        return int(hour)
    try:
        return datetime.fromisoformat(str(clock.get("iso"))).hour
    except ValueError:
        return None


def _fit(d: Draw, text: str, width: int, size: int) -> int:
    while size > 12 and d.textlength(text, load_font(size, True, not text.isascii())) > width:
        size -= 1
    return size


def _pill(d: Draw, end: int, y: int, text: str, bg: Ink, ink: Ink, size: int = 17) -> None:
    size = _fit(d, text, 130, size)
    font = load_font(size, True, not text.isascii())
    width = min(round(d.textlength(text, font)) + 2, 132)
    r = max(14, size)
    x = end - width - 24
    d.rounded_rectangle((x, y - r, end, y + r), r, bg, BLACK, 2)
    label(d, x + 12, y, width, text, size, True, ink)


def _header(d: Draw, clock: Fields, lab: Fields, hour: int | None) -> None:
    d.rounded_rectangle((23, 23, 60, 58), 6, RED, BLACK, 2)
    d.rectangle((25, 34, 58, 53), WHITE)
    d.line((27, 54, 56, 54), WHITE, 3)
    for x in (33, 50):
        d.rounded_rectangle((x - 2, 18, x + 2, 28), 2, BLACK)
    d.line([(33, 44), (39, 49), (49, 39)], BLUE, 4)
    date = clock.get("date_cn") or clock.get("date") or "PaperBoard"
    size = _fit(d, date, 152, 38 if clock.get("date_cn") else 27)
    label(d, 73, 40, 152, date, size, True)
    width = min(152, round(d.textlength(date, load_font(size, True, not date.isascii()))))
    day = clock.get("weekday_cn") or clock.get("weekday") or ""
    space = 214 - width
    label(d, 85 + width, 42, space, day, _fit(d, day, space, 20), True)
    total = lab.get("total") or 0
    if total > 0:
        online = lab.get("online", 0)
        d.ellipse((483, 34, 497, 48), GREEN if online == total else RED, BLACK, 2)
        status = f"LAB {online}/{total}"
        label(d, 505, 41, 74, status, _fit(d, status, 74, 15), True)
    if hour is not None:
        _, title, bg, ink = next((p for p in _PERIODS if hour >= p[0]), _PERIODS[0])
        _pill(d, 463 if total > 0 else 577, 40, title, bg, ink)
    d.line((23, 76, 520, 76), BLACK, 3)
    swatch(d, 529, 72)


def _weather(image: Image.Image, d: Draw, weather: Fields, night: bool) -> None:
    condition = " ".join(str(weather.get("condition") or "")[:256].split())
    kind = weather_kind(weather.get("weather_code"), condition)
    d.ellipse((23, 97, 37, 111), BLUE)
    d.polygon([(24, 107), (36, 107), (30, 116)], BLUE)
    d.ellipse((28, 102, 32, 106), WHITE)
    label(d, 45, 106, 202, weather.get("location") or "HKUST Clear Water Bay", 16, True)
    image.paste(weather_icon(kind, night), (24, 126))
    temp = number(weather.get("temperature_c")) + "°"
    label(d, 117, 168, 129, temp, _fit(d, temp, 128, 84), True)
    caption = condition or kind.capitalize() or "Unavailable"
    label(d, 23, 231, 130, caption, _fit(d, caption, 130, 19), True, BLUE)
    rain = weather.get("rain_prob_pct")
    if rain and rain > 0:
        d.polygon([(165, 222), (170, 232), (160, 232)], BLUE)
        d.ellipse((160, 228, 170, 238), BLUE)
    probability = f"Rain {number(rain)}%"
    label(d, 175, 231, 74, probability, _fit(d, probability, 74, 15), True)
    label(d, 23, 265, 108, f"High {number(weather.get('high_c'))}°", 19)
    label(d, 246, 265, 108, f"Low {number(weather.get('low_c'))}°", 19, right=True)
    _desk(image, d, kind, night)


def _desk(image: Image.Image, d: Draw, kind: str, night: bool) -> None:
    image.paste(companion(kind, night), (21, 287))
    d.line((23, 378, 246, 378), BLACK, 2)
    messages = {"clear": "好天气", "rain": "带把伞哦", "thunderstorm": "小心雷雨"}
    message = "早点休息" if night else messages.get(kind, "喝杯热茶")
    d.rounded_rectangle((151, 312, 244, 350), 18, WHITE, BLACK, 2)
    d.line([(153, 334), (143, 345), (160, 344)], BLACK, 2)
    d.polygon([(159, 331), (147, 343), (165, 342)], WHITE)
    label(d, 198 - len(message) * 9, 331, 77, message, 18, True)


def _task(d: Draw, y: int, task: Fields) -> None:
    late = task.get("overdue")
    priority = task.get("priority") or 0
    color = RED if late or priority >= 4 else YELLOW if priority == 3 else BLUE
    d.ellipse((291, y - 7, 305, y + 7), color, BLACK, 2)
    due = str(task.get("due_date") or "")[:10]
    title = str(task.get("title") or "Untitled")[:4096]
    font = load_font(20, False, not title.isascii())
    for i, line in enumerate(wrap_text(d, title, font, 260, 1 if due or late else 2)):
        label(d, 317, y + i * 25, 260, line, 20, font=font)
    if due or late:
        date = due[5:] if len(due) == 10 else due
        label(
            d, 317, y + 24, 260, ("LATE  " if late else "") + date, 15, True, RED if late else BLUE
        )


def _tasks(d: Draw, source: Fields) -> None:
    d.line((267, 97, 267, 379), BLACK, 2)
    label(d, 290, 106, 120, "UP NEXT", _fit(d, "UP NEXT", 120, 23), True)
    rows = open_tasks(source)
    total = source.get("total_open", len(rows))
    late = source.get("overdue_count") or 0
    if source:
        count = f"{total} open" + (f"  /  {late} late" if late else "")
        _pill(d, 577, 106, count, WHITE, BLACK, 14)
    if not source:
        label(d, 291, 167, 270, "Connect Vikunja", 21)
    elif not total and not rows:
        d.ellipse((408, 191, 458, 241), GREEN, BLACK, 3)
        d.line([(419, 215), (429, 225), (447, 206)], BLACK, 5)
        text = "All caught up!"
        width = round(d.textlength(text, load_font(25, True, False)))
        label(d, 433 - width // 2, 269, width + 2, text, 25, True)
    for i, task in enumerate(rows[:4]):
        _task(d, 156 + 63 * i, task)


class OverviewScene:
    name = "overview"
    description = "Today, weather, tasks and homelab"
    required_providers = ("clock", "weather", "vikunja", "beszel")

    def render(self, data: Fields, size: tuple[int, int]) -> Image.Image:
        image, draw = paper()
        clock = data.get("clock") or {}
        hour = _hour(clock)
        _header(draw, clock, data.get("beszel") or {}, hour)
        _weather(
            image, draw, data.get("weather") or {}, hour is not None and (hour >= 22 or hour < 6)
        )
        _tasks(draw, data.get("vikunja") or {})
        return image.resize(size, Image.Resampling.NEAREST)
