"""Canonical RGB frames for the six inks of a Spectra 6 panel."""

import hashlib
import struct
from typing import Literal

from PIL import Image, ImageOps

SPECTRA_6_COLORS = (
    (0, 0, 0),
    (255, 255, 255),
    (255, 255, 0),
    (255, 0, 0),
    (0, 0, 255),
    (0, 255, 0),
)
# Paper-white normalized panel measurements, in the same signal order as above.
SPECTRA_6_MEASURED_COLORS: tuple[tuple[int, int, int], ...] = (
    (18, 12, 34),
    (223, 232, 238),
    (239, 226, 33),
    (116, 33, 19),
    (42, 89, 189),
    (86, 112, 107),
)
_MEASURED_BYTES = bytes(channel for color in SPECTRA_6_MEASURED_COLORS for channel in color)
_PALETTE_BYTES = bytes(channel for color in SPECTRA_6_COLORS for channel in color)


def _is_signal(image: Image.Image) -> bool:
    colors = image.getcolors(maxcolors=len(SPECTRA_6_COLORS))
    return colors is not None and all(color in SPECTRA_6_COLORS for _, color in colors)


def _nearest_measured_index(red: int, green: int, blue: int) -> int:
    best = 3 * 255**2 + 1
    match = 0
    for index, (r, g, b) in enumerate(SPECTRA_6_MEASURED_COLORS):
        distance = (red - r) ** 2 + (green - g) ** 2 + (blue - b) ** 2
        if distance < best:
            best, match = distance, index
    return match


def _nearest_index(red: int, green: int, blue: int) -> int:
    # Pillow's palette cache groups nearby RGB values, which can cross ink boundaries.
    # For each channel, changing the ink from 0 to 255 reduces the squared distance
    # by 255 * (2 * channel - 255). Maximize that gain in SPECTRA_6_COLORS order.
    r, g, b = 2 * red - 255, 2 * green - 255, 2 * blue - 255
    gains = (0, r + g + b, r + g, r, b, g)
    return gains.index(max(gains))


def prepare_frame(
    image: Image.Image,
    size: tuple[int, int] = (600, 400),
    fit: Literal["cover", "contain"] = "cover",
    dither: bool = True,
    *,
    calibrated: bool = True,
) -> Image.Image:
    """Composite transparency onto paper, fit the canvas and map to physical inks."""
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        rgb = Image.new("RGB", image.size, "white")
        rgb.paste(rgba, mask=rgba.getchannel("A"))
    else:
        rgb = image.convert("RGB")

    if fit == "cover":
        canvas = ImageOps.fit(rgb, size, method=Image.Resampling.LANCZOS)
    elif fit == "contain":
        canvas = ImageOps.pad(rgb, size, method=Image.Resampling.LANCZOS, color="white")
    else:
        raise ValueError(f"Unsupported fit: {fit}")

    if _is_signal(canvas):
        return canvas

    if dither:
        palette = Image.new("P", (1, 1))
        palette.putpalette(_MEASURED_BYTES if calibrated else _PALETTE_BYTES)
        indexed = canvas.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)
    else:
        pixels = struct.iter_unpack("BBB", canvas.tobytes())
        nearest = _nearest_measured_index if calibrated else _nearest_index
        indices = bytes(nearest(r, g, b) for r, g, b in pixels)
        indexed = Image.frombytes("P", size, indices)
    indexed.putpalette(_PALETTE_BYTES)
    return indexed.convert("RGB")


def render_calibrated_preview(frame: Image.Image) -> Image.Image:
    """Show measured ink colors without changing the signal frame or its geometry."""
    if frame.mode != "RGB" or frame.has_transparency_data or not _is_signal(frame):
        frame = prepare_frame(frame, frame.size)
    # Canonical signals occupy distinct palette cache bins. Recover their indices
    # without error diffusion, then exchange only the palette.
    palette = Image.new("P", (1, 1))
    palette.putpalette(_PALETTE_BYTES)
    indexed = frame.quantize(palette=palette, dither=Image.Dither.NONE)
    indexed.putpalette(_MEASURED_BYTES)
    return indexed.convert("RGB")


def compute_frame_hash(image: Image.Image) -> str:
    """Hash the frame geometry, mode and uncompressed RGB content."""
    digest = hashlib.sha256(struct.pack(">II", *image.size))
    digest.update(image.mode.encode("ascii") + b"\0")
    digest.update(image.convert("RGB").tobytes())
    return digest.hexdigest()
