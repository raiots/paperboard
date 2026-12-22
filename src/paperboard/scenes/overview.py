"""Date, local weather and the next four actions."""

from collections.abc import Mapping
from typing import Any

from PIL import Image

from paperboard.renderer.fonts import (
    BLACK,
    BLUE,
    GREEN,
    RED,
    WHITE,
    Draw,
    label,
    masthead,
    paper,
)
from paperboard.scenes.tasks import open_tasks, task_row


def number(value: object) -> str:
    return f"{value:.0f}" if isinstance(value, (int, float)) else "--"


def _weather(draw: Draw, weather: Mapping[str, Any]) -> None:
    label(draw, 26, 125, 231, weather.get("location") or "HKUST Clear Water Bay", 17, True)
    label(draw, 22, 192, 239, number(weather.get("temperature_c")) + "°", 91, True)
    label(draw, 26, 262, 231, weather.get("condition") or "Weather unavailable", 22, True, BLUE)
    label(
        draw,
        26,
        314,
        231,
        f"High {number(weather.get('high_c'))}°    Low {number(weather.get('low_c'))}°",
        19,
    )
    label(draw, 26, 355, 231, f"Rain   {number(weather.get('rain_prob_pct'))}%", 19)


def _header(draw: Draw, clock: Mapping[str, Any], lab: Mapping[str, Any]) -> None:
    masthead(draw)
    label(draw, 86, 27, 196, clock.get("weekday_cn") or clock.get("weekday") or "TODAY", 16, True)
    label(draw, 26, 62, 255, clock.get("date_cn") or clock.get("date") or "PaperBoard", 29, True)
    label(draw, 287, 48, 166, str(clock.get("time") or "--:--")[:5], 52, True)
    total = lab.get("total")
    offline = lab.get("offline") or 0
    color = RED if offline else GREEN if total and lab.get("online") == total else BLACK
    draw.rounded_rectangle((464, 32, 574, 65), 16, color)
    status = f"LAB  {lab.get('online', 0)}/{total}" if total else "LAB   —"
    label(draw, 479, 48, 83, status, 15, True, WHITE if color == BLACK else BLACK)


class OverviewScene:
    name = "overview"
    description = "Today, weather, tasks and homelab"
    required_providers = ("clock", "weather", "vikunja", "beszel")

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        image, draw = paper()
        _header(draw, data.get("clock") or {}, data.get("beszel") or {})
        _weather(draw, data.get("weather") or {})
        draw.line((271, 117, 271, 375), BLACK)
        source = data.get("vikunja") or {}
        rows = open_tasks(source)
        label(draw, 291, 125, 275, "UP NEXT", 16, True, BLUE)
        if not rows:
            label(draw, 291, 175, 275, "No pending tasks" if source else "Connect Vikunja", 21)
        for i, task in enumerate(rows[:4]):
            task_row(draw, 291, 164 + i * 59, task, True)
        return image.resize(size, Image.Resampling.NEAREST)
