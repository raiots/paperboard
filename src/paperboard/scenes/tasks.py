"""The shared reading list and the full task sheet."""

from collections.abc import Mapping
from typing import Any

from PIL import Image

from paperboard.renderer.fonts import (
    BLACK,
    BLUE,
    RED,
    YELLOW,
    Draw,
    label,
    masthead,
    paper,
)


def open_tasks(source: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [row for row in source.get("tasks") or [] if row and not row.get("done")]


def task_row(draw: Draw, x: int, y: int, task: Mapping[str, Any], compact: bool) -> None:
    priority = task.get("priority") or 0
    color = RED if priority >= 4 else YELLOW if priority == 3 else BLUE
    draw.ellipse((x, y - 6, x + 12, y + 6), color, BLACK)
    due = str(task.get("due_date") or "")[:10]
    late = task.get("overdue")
    tag = ("LATE " if late else "") + (due[5:] if len(due) == 10 else due)
    width = 574 - x - 23
    if tag:
        if compact:
            label(draw, x + 23, y + 23, width, tag, 14, True, RED if late else BLUE)
        else:
            width -= 112
            label(draw, 574, y, 105, tag, 15, True, RED if late else BLUE, right=True)
    label(draw, x + 23, y, width, task.get("title") or "Untitled", 19 if compact else 21)


class TasksScene:
    name = "tasks"
    description = "Open tasks and deadlines"
    required_providers = ("clock", "vikunja")

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        image, draw = paper()
        masthead(draw)
        source = data.get("vikunja") or {}
        rows = open_tasks(source)
        label(draw, 86, 27, 460, (data.get("clock") or {}).get("date") or "VIKUNJA", 15, True)
        label(draw, 26, 62, 214, "Tasks", 45, True)
        label(draw, 251, 63, 144, f"{source.get('total_open', len(rows))} open", 22, True)
        count = source.get("overdue_count") or 0
        label(draw, 574, 63, 172, f"{count} overdue", 22, True, RED if count else BLACK, right=True)
        if not rows:
            label(draw, 26, 175, 530, "No pending tasks" if source else "Connect Vikunja", 28)
        for index, task in enumerate(rows[:6]):
            y = 120 + index * 47
            task_row(draw, 26, y, task, False)
            draw.line((26, y + 24, 573, y + 24), BLACK)
        return image.resize(size, Image.Resampling.NEAREST)
