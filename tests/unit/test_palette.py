"""Spectra 6 color, fitting, and frame identity tests."""

from typing import Literal

import pytest
from PIL import Image

from paperboard.renderer.palette import (
    SPECTRA_6_COLORS,
    SPECTRA_6_MEASURED_COLORS,
    compute_frame_hash,
    prepare_frame,
    render_calibrated_preview,
)
from paperboard.renderer.test_card import render_welcome_frame

INKS = {(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0)}


def _colors(image: Image.Image) -> set[object]:
    colors = image.getcolors(maxcolors=6)
    assert colors is not None
    return {color for _, color in colors}


@pytest.mark.parametrize("dither", [False, True])
def test_quantization_preserves_inks_and_excludes_other_colors(dither: bool) -> None:
    assert set(SPECTRA_6_COLORS) == INKS
    image = Image.linear_gradient("L").convert("RGB")
    for i, color in enumerate(SPECTRA_6_COLORS):
        image.putpixel((i, 0), color)
    frame = prepare_frame(image, image.size, dither=dither, calibrated=False)
    assert frame.mode == "RGB"
    assert _colors(frame) == INKS
    assert [frame.getpixel((i, 0)) for i in range(6)] == list(SPECTRA_6_COLORS)


def test_dithering_diffuses_error_across_flat_gray() -> None:
    image = Image.new("RGB", (40, 40), (90, 90, 90))
    assert _colors(prepare_frame(image, image.size, dither=False, calibrated=False)) == {(0, 0, 0)}
    assert len(_colors(prepare_frame(image, image.size, dither=True, calibrated=False))) > 1
    assert _colors(prepare_frame(image, image.size, dither=False)) == {(0, 255, 0)}
    assert len(_colors(prepare_frame(image, image.size, dither=True))) > 1


def test_cover_and_contain_center_the_image() -> None:
    source = Image.new("RGB", (120, 40), "red")
    source.paste("blue", (40, 0, 80, 40))
    cover = prepare_frame(source, (60, 60), dither=False)
    contain = prepare_frame(source, (60, 60), fit="contain", dither=False)
    assert cover.size == contain.size == (60, 60)
    assert _colors(cover) == {(0, 0, 255)}
    assert contain.getpixel((30, 30)) == (0, 0, 255)
    assert contain.getpixel((0, 30)) == (255, 0, 0)
    assert contain.getpixel((30, 0)) == contain.getpixel((30, 59)) == (255, 255, 255)


def test_alpha_is_composited_over_white() -> None:
    image = Image.new("RGBA", (3, 1))
    image.putdata([(0, 0, 255, 0), (0, 0, 0, 32), (255, 0, 0, 255)])
    result = prepare_frame(image, image.size, dither=False)
    assert [result.getpixel((x, 0)) for x in range(3)] == [
        (255, 255, 255),
        (255, 255, 255),
        (255, 0, 0),
    ]


def test_hash_covers_geometry_mode_and_pixels() -> None:
    image = Image.new("RGB", (8, 2))
    digest = compute_frame_hash(image)
    assert len(bytes.fromhex(digest)) == 32
    assert digest == compute_frame_hash(image.copy())
    assert digest != compute_frame_hash(Image.new("RGB", (2, 8)))
    assert digest != compute_frame_hash(image.convert("RGBA"))
    image.putpixel((0, 0), (255, 0, 0))
    assert digest != compute_frame_hash(image)


def test_card_uses_all_six_inks_and_is_repeatable() -> None:
    card = render_welcome_frame()
    assert card.size == (600, 400)
    assert _colors(card) == INKS
    assert card == render_welcome_frame()
    assert card != render_welcome_frame(mode="waveshare")


def test_nearest_ink_is_exact_at_palette_cache_boundaries() -> None:
    samples = [(125, 131, 190), (128, 1, 130), (130, 1, 128), (79, 179, 238)]
    source = Image.new("RGB", (len(samples), 1))
    source.putdata(samples)
    frame = prepare_frame(source, source.size, dither=False, calibrated=False)
    for x, (r, g, b) in enumerate(samples):
        distances = {ink: (r - ink[0]) ** 2 + (g - ink[1]) ** 2 + (b - ink[2]) ** 2 for ink in INKS}
        assert frame.getpixel((x, 0)) == min(distances, key=distances.__getitem__)


MEASURED = (
    (18, 12, 34),
    (223, 232, 238),
    (239, 226, 33),
    (116, 33, 19),
    (42, 89, 189),
    (86, 112, 107),
)


@pytest.mark.parametrize("dither", [False, True])
@pytest.mark.parametrize("fit", ["cover", "contain"])
def test_canonical_frames_are_bit_exact_after_fitting(
    dither: bool, fit: Literal["cover", "contain"]
) -> None:
    source = Image.new("RGB", (6, 2))
    source.putdata(SPECTRA_6_COLORS * 2)
    assert prepare_frame(source, source.size, fit, dither) == source
    assert prepare_frame(Image.new("RGB", (1, 1), "lime"), (8, 8), fit, dither) == Image.new(
        "RGB", (8, 8), "lime"
    )


@pytest.mark.parametrize("dither", [False, True])
def test_measured_inks_round_trip_through_canonical_signals(dither: bool) -> None:
    assert SPECTRA_6_MEASURED_COLORS == MEASURED
    physical = Image.new("RGB", (6, 1))
    physical.putdata(MEASURED)
    signal = prepare_frame(physical, physical.size, dither=dither)
    assert signal.tobytes() == bytes.fromhex("000000 ffffff ffff00 ff0000 0000ff 00ff00")
    assert render_calibrated_preview(signal) == physical
    assert render_calibrated_preview(physical) == physical
    ideal = prepare_frame(physical, physical.size, dither=False, calibrated=False)
    assert ideal.getpixel((3, 0)) == ideal.getpixel((5, 0)) == (0, 0, 0)


def test_measured_nearest_ink_resolves_adjacent_values_in_same_cache_bin() -> None:
    image = Image.new("RGB", (2, 1))
    image.putdata([(4, 80, 90), (5, 80, 90)])
    frame = prepare_frame(image, image.size, dither=False)
    assert frame.tobytes() == bytes.fromhex("000000 00ff00")


def test_dithering_uses_measured_error_before_signal_mapping() -> None:
    image = Image.linear_gradient("L").convert("RGB")
    palette = Image.new("P", (1, 1))
    palette.putpalette(bytes(channel for ink in MEASURED for channel in ink))
    reference = image.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)
    signal = prepare_frame(image, image.size)
    assert render_calibrated_preview(signal) == reference.convert("RGB")
