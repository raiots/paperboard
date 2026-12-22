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
_PALETTE_BYTES = bytes(channel for color in SPECTRA_6_COLORS for channel in color)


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

    if dither:
        palette = Image.new("P", (1, 1))
        palette.putpalette(_PALETTE_BYTES)
        indexed = canvas.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)
    else:
        pixels = struct.iter_unpack("BBB", canvas.tobytes())
        indices = bytes(_nearest_index(r, g, b) for r, g, b in pixels)
        indexed = Image.frombytes("P", size, indices)
        indexed.putpalette(_PALETTE_BYTES)
    return indexed.convert("RGB")


def compute_frame_hash(image: Image.Image) -> str:
    """Hash the frame geometry, mode and uncompressed RGB content."""
    digest = hashlib.sha256(struct.pack(">II", *image.size))
    digest.update(image.mode.encode("ascii") + b"\0")
    digest.update(image.convert("RGB").tobytes())
    return digest.hexdigest()
