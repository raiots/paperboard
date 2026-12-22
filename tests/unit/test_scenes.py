"""Offline rendering checks and repeatable visual review fixtures."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from paperboard.renderer.fonts import load_font, paper, truncate_text, wrap_text
from paperboard.renderer.palette import SPECTRA_6_COLORS
from paperboard.scenes import create_default_scene_registry


def sample_data() -> dict[str, Any]:
    titles = [
        "核对实验数据 / Verify baseline with the team",
        "Review API changes",
        "预约会议室 · 清水湾",
        "Send weekly summary",
        "办公室设备维护与版本升级记录",
        "Read the new manuscript",
    ]
    return dict(
        clock=dict(date_cn="12月22日", date="2026-12-22", weekday_cn="星期二", time="08:35"),
        weather=dict(
            location="香港科技大学清水湾",
            temperature_c=24,
            high_c=26,
            low_c=20,
            rain_prob_pct=30,
            condition="Partly cloudy",
        ),
        vikunja=dict(
            total_open=6,
            overdue_count=1,
            tasks=[
                dict(title=title, priority=5 - i, due_date=f"2026-12-{21 + i}", overdue=i == 0)
                for i, title in enumerate(titles)
            ],
        ),
        beszel=dict(
            online=4,
            total=5,
            offline=1,
            systems=[
                dict(
                    name=name,
                    status="up" if i != 3 else "down",
                    cpu_pct=23 + i * 8,
                    mem_pct=59 - i * 7,
                    disk_pct=92 - i * 9,
                    temp_c=40 + i,
                )
                for i, name in enumerate(
                    ["rock-3c", "实验室 NAS", "devnode", "west-backup", "compute-01"]
                )
            ],
        ),
        request=dict(
            title="实验完成 / Run complete",
            subtitle="LAB NOTES    /    04",
            message=(
                "香港科技大学清水湾 · 数据已同步。\n"
                "The latest evaluation is ready for review. "
                "Please check the results before the afternoon meeting."
            ),
            accent="red",
        ),
    )


def test_rendering() -> None:
    registry = create_default_scene_registry()
    assert len(registry.metadata()) == 6
    for entry in registry.metadata():
        scene = registry.get(entry["name"])
        for data in ({}, sample_data(), dict(request=dict(title="长" * 500, message="W" * 500))):
            image = scene.render(data, (600, 400))
            assert image.size == (600, 400)
            assert image.mode == "RGB"
            colors = image.getcolors(6)
            assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)
            assert all(
                image.crop(box).getcolors() == [(n, (255, 255, 255))]
                for box, n in [
                    ((0, 0, 600, 8), 4800),
                    ((0, 392, 600, 400), 4800),
                    ((0, 0, 8, 400), 3200),
                    ((592, 0, 600, 400), 3200),
                ]
            )
    with pytest.raises(ValueError):
        registry.register(registry.get("tasks"))


def test_wrapping() -> None:
    _, draw = paper()
    font = load_font(19)
    for width in (1, 36, 125, 220):
        for value in ("天气温度" * 50, "longword" * 80, "CJK 香港科技大学 · abc " * 80):
            lines = wrap_text(draw, value, font, width, 3)
            assert len(lines) <= 3
            for line in [*lines, truncate_text(draw, value, font, width)]:
                assert draw.textlength(line, font) <= width
    assert wrap_text(draw, "Hello\nworld", font, 200, 3) == ["Hello", "world"]


def test_media(tmp_path: Path) -> None:
    scene = create_default_scene_registry().get("custom")
    path = tmp_path / "sample.png"
    Image.new("RGB", (20, 20), "blue").save(path)
    request: dict[str, Any] = dict(image_path=path, caption="Caption", fit="contain")
    image = scene.render({"request": request}, (600, 400))
    assert image.getpixel((0, 0)) == (255, 255, 255)
    assert image.getpixel((300, 200)) == (0, 0, 255)
    assert image.getpixel((300, 399)) == (255, 255, 255)
    path.write_bytes(b"bad")
    assert (
        scene.render({"request": request}, (600, 400)).tobytes()
        == scene.render({}, (600, 400)).tobytes()
    )
