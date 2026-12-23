"""A five-host resource sheet."""

from collections.abc import Mapping
from typing import Any

from PIL import Image

from paperboard.renderer.fonts import (
    BLACK,
    BLUE,
    GREEN,
    RED,
    Draw,
    label,
    masthead,
    paper,
)
from paperboard.scenes.overview import number


def _meter(draw: Draw, x: int, y: int, value: Any) -> None:
    present = isinstance(value, (int, float))
    label(draw, x, y - 6, 78, number(value) + "%" if present else "--", 17, True)
    draw.line((x, y + 10, x + 75, y + 10), BLACK)
    if present and value > 0:
        length = round(min(100, value) * 0.75)
        draw.rectangle((x, y + 8, x + length, y + 12), RED if value >= 90 else BLUE)


class InfrastructureScene:
    name = "infrastructure"
    description = "Host availability and resource use"
    required_providers = ("clock", "beszel")

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        image, draw = paper()
        masthead(draw)
        source = data.get("beszel") or {}
        systems = source.get("systems") or []
        label(draw, 86, 27, 455, (data.get("clock") or {}).get("time") or "BESZEL", 15, True)
        label(draw, 26, 62, 293, "Homelab", 44, True)
        summary = f"{source.get('online', '-')} / {source.get('total', '-')} online"
        label(draw, 574, 62, 236, summary, 24, True, right=True)
        for x, title in zip(
            (26, 231, 330, 429, 524), ("HOST", "CPU", "RAM", "DISK", "TEMP"), strict=True
        ):
            label(draw, x, 117, 55, title, 14, True)
        if not systems:
            label(draw, 26, 175, 530, "No hosts" if source else "Connect Beszel", 28)
        for i, host in enumerate(systems[:5]):
            y = 158 + i * 49
            up = str(host.get("status")).lower() in ("up", "online")
            draw.rectangle((26, y - 11, 78, y + 11), GREEN if up else RED)
            label(draw, 52, y, 48, "UP" if up else "DOWN", 13, True, center=True)
            label(draw, 88, y, 130, host.get("name") or "Unnamed", 18, True)
            for j, key in enumerate(("cpu_pct", "mem_pct", "disk_pct")):
                _meter(draw, 231 + j * 99, y, host.get(key))
            label(draw, 524, y, 51, number(host.get("temp_c")) + "°", 17)
        return image.resize(size, Image.Resampling.NEAREST)
