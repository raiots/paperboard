"""Inspect the actual binary ink, independently of font ascent and bearings."""

from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

from paperboard.renderer import fonts
from paperboard.renderer.fonts import BLACK, WHITE, Ink, label, paper
from paperboard.renderer.palette import SPECTRA_6_COLORS
from paperboard.scenes import create_default_scene_registry
from paperboard.scenes.ambient import BreakScene, RestScene
from paperboard.scenes.overview import OverviewScene

_SIZE = (600, 400)
_DATA = {
    "clock": {"time": "15:00"},
    "weather": {"weather_code": 0, "condition": "Clear"},
    "vikunja": {"total_open": 5, "tasks": [{"title": "清水湾 · Clear Water Bay"}]},
    "beszel": {"online": 1, "total": 1, "systems": [{"name": "实验室", "status": "up"}]},
    "request": {"message": "下午好 · Good afternoon"},
}


@pytest.mark.parametrize(
    "name", ["overview", "tasks", "infrastructure", "message", "break", "rest"]
)
def test_binary_scene_inks(name: str) -> None:
    frame = create_default_scene_registry().get(name).render(_DATA, _SIZE)
    colors = frame.getcolors(6)
    assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)


def _centered(frame: Image.Image, box: tuple[int, int, int, int], ink: Ink = BLACK) -> None:
    # Symmetric insets exclude rounded corners, outlines and the speech bubble tail.
    left, top, right, bottom = box
    pad = 8 if bottom - top >= 38 else 5
    interior = frame.crop((left + 9, top + pad, right - 8, bottom - pad + 1))
    pixels = [
        (x, y)
        for y in range(interior.height)
        for x in range(interior.width)
        if interior.getpixel((x, y)) == ink
    ]
    assert pixels
    xs, ys = zip(*pixels, strict=True)
    gaps = min(xs), min(ys), interior.width - 1 - max(xs), interior.height - 1 - max(ys)
    assert min(gaps) > 0, gaps
    assert abs(gaps[0] - gaps[2]) <= 2 and abs(gaps[1] - gaps[3]) <= 2, gaps


def test_overview_pills() -> None:
    frame = OverviewScene().render(_DATA, _SIZE)
    for y, end, ink in [(40, 463, WHITE), (106, 577, BLACK)]:
        # Locate the left outline of the right-aligned pill via the white gutter.
        left = next(x for x in range(end - 160, end) if frame.getpixel((x, y)) == BLACK)
        top = next(t for t in range(y - 20, y) if frame.getpixel(((left + end) // 2, t)) == BLACK)
        _centered(frame, (left, top, end, 2 * y - top), ink)


@pytest.mark.parametrize("hour, code", [(15, 0), (15, 3), (15, 61), (15, 95), (22, 0)])
def test_speech_bubble(hour: int, code: int) -> None:
    data = {"clock": {"time": f"{hour}:00"}, "weather": {"weather_code": code}}
    frame = OverviewScene().render(data, _SIZE)
    _centered(frame, (151, 312, 244, 350))


def test_empty_task_message() -> None:
    frame = OverviewScene().render({"vikunja": {"total_open": 0}}, _SIZE)
    _centered(frame, (289, 244, 577, 294))


def test_host_status_badges() -> None:
    scene = create_default_scene_registry().get("infrastructure")
    data = {"beszel": {"systems": [{"status": "up"}, {"status": "down"}]}}
    frame = scene.render(data, _SIZE)
    for y in (158, 207):
        badge = frame.crop((26, y - 11, 79, y + 12))
        box = ImageChops.invert(badge.getchannel("R" if y == 207 else "G")).getbbox()
        assert box
        left, top, right, bottom = box
        assert abs(left + right - badge.width) <= 2
        assert abs(top + bottom - badge.height) <= 2


@pytest.mark.parametrize("scene", [BreakScene, RestScene])
def test_ambient_text_centered_between_dot_and_border(
    scene: type[BreakScene], tmp_path: Path
) -> None:
    frame = scene(tmp_path).render(_DATA, _SIZE)
    right = next(x for x in range(300, 60, -1) if frame.getpixel((x, 44)) == BLACK)
    _centered(frame, (54, 20, right, 68))


@pytest.mark.parametrize("size", [14, 17, 22, 52])
def test_bold_preserves_counters(size: int) -> None:
    counts = []
    for bold in (False, True):
        frame, draw = paper()
        label(draw, 20, 80, 300, "OO", size, bold)
        frame = frame.crop((0, 40, 180, 120))
        counts.append(frame.histogram()[0])
        ImageDraw.floodfill(frame, (0, 0), BLACK)
        # Both counters retain open white space even after filling the exterior.
        assert frame.histogram()[255] > size * size * 0.12
    assert counts[1] > counts[0] * 1.1


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_label_uses_visible_edges(align: str) -> None:
    frame, draw = paper()
    label(
        draw, 300, 100, 135, "jgy · 湾", 24, True, center=align == "center", right=align == "right"
    )
    box = ImageChops.invert(frame).getbbox()
    assert box
    left, top, right, bottom = box
    assert abs(top + bottom - 200) <= 1
    assert right - left <= 135
    if align == "center":
        assert abs(left + right - 600) <= 1
    else:
        assert (left if align == "left" else right) == 300


def test_fitted_overview_labels_are_not_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    original = fonts.truncate_text
    lines = {}

    def record(draw: fonts.Draw, text: str, font: fonts.Font, max_width: int) -> str:
        result = original(draw, text, font, max_width)
        lines[text] = result
        return result

    monkeypatch.setattr(fonts, "truncate_text", record)
    weather = {"temperature_c": 22, "weather_code": 0}
    OverviewScene().render({**_DATA, "weather": weather}, _SIZE)
    for text in ("22°", "午后 · Afternoon", "5 open", "好天气"):
        assert lines[text] == text


def test_overview_heading_has_six_separate_letters() -> None:
    frame = OverviewScene().render(_DATA, _SIZE)
    heading = ImageChops.invert(frame.crop((285, 85, 411, 125)))
    columns, _ = heading.getprojection()
    assert bytes(columns).count(b"\x00\x01") == 6


def test_bitmap_fallback_without_freetype(monkeypatch: pytest.MonkeyPatch) -> None:
    from PIL import ImageFont

    bitmap = ImageFont.load_default_imagefont()
    assert not isinstance(bitmap, ImageFont.FreeTypeFont)

    def no_freetype(*args: object, **kwargs: object) -> object:
        raise ImportError("The _imagingft C module is not installed")

    def default_without_size(size: float | None = None) -> ImageFont.ImageFont:
        if size is not None:
            raise ImportError("The _imagingft C module is not installed")
        return bitmap

    monkeypatch.setattr(ImageFont, "truetype", no_freetype)
    monkeypatch.setattr(ImageFont, "load_default", default_without_size)
    fonts.load_font.cache_clear()
    fonts._render_face.cache_clear()
    try:
        frame, draw = paper()
        loaded = fonts.load_font(20, True, True)
        assert loaded is bitmap
        assert fonts.bold_width(draw, "PaperBoard", 20) > 0
        assert fonts.wrap_text(draw, "PaperBoard fallback test", loaded, 80, 3)
        label(draw, 300, 100, 200, "PaperBoard", 20, True, center=True, font=bitmap)
        assert ImageChops.invert(frame).getbbox() is not None
    finally:
        fonts.load_font.cache_clear()
        fonts._render_face.cache_clear()


def test_wrapped_non_final_lines_never_retruncate_in_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame, draw = paper()
    font = fonts.load_font(20, False, True)
    text = "完成师兄仓库的 CI 配置与实验指标整理测试边界宽度 " * 4
    lines = fonts.wrap_text(draw, text, font, 173, 4)
    assert len(lines) >= 2
    drawn: list[str] = []
    original = fonts.truncate_text

    def record(d: fonts.Draw, value: str, f: fonts.Font, max_width: int) -> str:
        out = original(d, value, f, max_width)
        drawn.append(out)
        return out

    monkeypatch.setattr(fonts, "truncate_text", record)
    for idx, line in enumerate(lines[:-1]):
        label(draw, 20, 40 + idx * 25, 173, line, 20, font=font)
    assert drawn == lines[:-1]
    assert all(not line.endswith("…") for line in drawn)
    assert frame.getcolors(6) is not None
