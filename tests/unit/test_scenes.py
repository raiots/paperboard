"""Offline rendering checks and repeatable visual review fixtures."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from paperboard.renderer.fonts import load_font, paper, truncate_text, wrap_text
from paperboard.renderer.palette import SPECTRA_6_COLORS
from paperboard.scenes import create_default_scene_registry
from paperboard.scenes.ambient import BreakScene, RestScene
from paperboard.scenes.companion import companion
from paperboard.scenes.overview import OverviewScene
from paperboard.scenes.weather_art import weather_icon, weather_kind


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
    assert len(registry.metadata()) == 8
    for entry in registry.metadata():
        scene = registry.get(entry["name"])
        for data in ({}, sample_data(), dict(request=dict(title="长" * 500, message="W" * 500))):
            image = scene.render(data, (600, 400))
            assert image.size == (600, 400)
            assert image.mode == "RGB"
            colors = image.getcolors(6)
            assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)
            if entry["name"] in {"break", "rest"}:
                continue  # Full-bleed illustrations have no paper margins.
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


@pytest.mark.parametrize("scene_type", [BreakScene, RestScene])
def test_ambient_fallback(tmp_path: Path, scene_type: type[BreakScene]) -> None:
    scene = scene_type(illustrations_dir=tmp_path)
    image = scene.render({}, (600, 400))
    assert image.size == (600, 400)
    colors = image.getcolors(6)
    assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)
    assert image.getpixel((46, 44)) == scene.ink
    assert image.getpixel((22, 44)) == (0, 0, 0)
    path = tmp_path / f"{scene.name}_bad.png"
    path.write_bytes(b"not a PNG")
    assert scene.render({}, (600, 400)) == image
    Image.new("1", (6001, 4000)).save(path)
    assert scene.render({}, (600, 400)) == image


def test_ambient_rotation(tmp_path: Path) -> None:
    red, blue, green = SPECTRA_6_COLORS[3:]
    for scene in (BreakScene(tmp_path), RestScene(tmp_path)):
        for index, color in enumerate((red, blue, green)):
            Image.new("RGB", (51, 69), color).save(tmp_path / f"{scene.name}_{index}.png")

    def frame(scene: BreakScene, **clock: str) -> Image.Image:
        image = scene.render({"clock": clock}, (600, 400))
        assert image.size == (600, 400) and image.mode == "RGB"
        colors = image.getcolors(6)
        assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)
        assert image.getpixel((46, 44)) == scene.ink
        return image

    walk, rest = BreakScene(tmp_path), RestScene(tmp_path)
    corner = (599, 399)
    first = frame(walk, time="09:50")
    assert first.getpixel(corner) == red
    assert first == frame(walk, time="09:59") == frame(walk)
    assert frame(walk, iso="2026-01-01T10:50:00+08:00").getpixel(corner) == blue
    evening = frame(rest, date="2026-01-01", time="20:00")
    assert evening.getpixel(corner) == blue
    assert evening == frame(rest, iso="2026-01-01T23:59:00+08:00")
    morning = frame(rest, iso="2026-01-02T00:00:00+08:00")
    assert morning.getpixel(corner) == red
    assert morning == frame(rest, date="2026-01-02", time="08:59")
    assert frame(rest, date="2026-01-02", time="20:00").getpixel(corner) == green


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


def test_weather_stamps_and_companion_moods() -> None:
    groups = {
        "clear": [0],
        "partly cloudy": [1, 2],
        "overcast": [3],
        "fog": [45, 48],
        "rain": [51, 57, 61, 67, 80, 82],
        "snow": [71, 77, 85, 86],
        "thunderstorm": [95, 99],
    }
    assert weather_kind(None, "Snow showers") == "snow"
    assert weather_kind(None, "Drizzle") == "rain"
    for kind, codes in groups.items():
        assert all(weather_kind(code) == kind for code in codes)
    icons = [weather_icon(kind, False) for kind in groups] + [weather_icon("clear", True)]
    cats = [companion(kind, False) for kind in ("clear", "overcast", "rain", "thunderstorm")]
    cats.append(companion("clear", True))
    assert all(companion(kind, True) == cats[-1] for kind in groups)
    for tiles in (icons, cats):
        assert len({tile.tobytes() for tile in tiles}) == len(tiles)
        for tile in tiles:
            colors = tile.getcolors(6)
            assert colors and 1 < len(colors) <= 6
            assert {ink for _, ink in colors} <= set(SPECTRA_6_COLORS)


def test_overview_periods_ignore_minutes_and_keep_dawn_asleep() -> None:
    scene = OverviewScene()
    data = sample_data()
    data["weather"].update(weather_code=0, condition="Clear")

    def frame(hour: int, minute: int, iso: bool = False) -> Image.Image:
        time = f"{hour:02}:{minute:02}"
        clock = {"iso": f"2026-12-22T{time}:00+08:00"} if iso else {"time": time}
        return scene.render({**data, "clock": clock}, (600, 400))

    headers = set()
    for start, end in ((5, 8), (9, 11), (12, 13), (14, 17), (18, 21), (22, 4)):
        box = (0, 0, 600, 80)
        header = frame(start, 0).crop(box)
        assert header == frame(end, 59, iso=True).crop(box)
        headers.add(header.tobytes())
    assert len(headers) == 6
    assert frame(14, 3) == frame(14, 59)
    for hour, night in ((5, True), (6, False), (21, False), (22, True)):
        image = frame(hour, 0)
        assert image.crop((24, 126, 108, 210)) == weather_icon("clear", night)
        assert image.crop((21, 287, 137, 378)) == companion("clear", night).crop((0, 0, 116, 91))


def test_overview_lab_and_task_limits() -> None:
    data = sample_data()
    scene = OverviewScene()
    size = (600, 400)
    data["clock"]["time"] = "14:03"
    data["vikunja"]["tasks"][0]["priority"] = 1
    image = scene.render(data, size)
    assert image.getpixel((490, 41)) == image.getpixel((298, 156)) == (255, 0, 0)
    assert image.crop((300, 15, 308, 65)).getcolors() == [(400, (255, 255, 255))]
    data["vikunja"]["tasks"][4]["title"] = "Hidden"
    assert scene.render(data, size) == image
    data["beszel"]["online"] = 5
    data["beszel"]["offline"] = 0
    assert scene.render(data, size).getpixel((490, 41)) == (0, 255, 0)
    data.pop("beszel")
    assert scene.render(data, size) == scene.render({**data, "beszel": {"total": 0}}, size)
    data["weather"].update(location="清水湾" * 100, condition="Snow showers", rain_prob_pct=100)
    for task in data["vikunja"]["tasks"]:
        task.update(title="Hello 世界 " * 100, due_date=None)
    image = scene.render(data, size)
    for box in ((252, 90, 263, 380), (273, 90, 284, 380), (580, 90, 600, 390)):
        margin = image.crop(box)
        assert margin.getcolors() == [(margin.width * margin.height, (255, 255, 255))]


def test_ghibli_companion_sprites_are_present_and_six_color() -> None:
    sprite_dir = Path(__file__).resolve().parents[2] / "assets" / "illustrations"
    for mood in ("tea", "clear", "rain", "thunderstorm", "sleep"):
        path = sprite_dir / f"companion_{mood}.png"
        assert path.is_file(), f"missing companion sprite: {path.name}"
        with Image.open(path) as img:
            assert img.size == (116, 92)
            assert img.mode == "RGB"
            colors = img.getcolors(maxcolors=6)
            assert colors is not None
            assert {color for _, color in colors} <= set(SPECTRA_6_COLORS)
