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

    palette = Image.new("P", (1, 1))
    palette.putpalette(_PALETTE_BYTES)
    method = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
    return canvas.quantize(palette=palette, dither=method).convert("RGB")


def compute_frame_hash(image: Image.Image) -> str:
    """Hash the frame geometry, mode and uncompressed RGB content."""
    digest = hashlib.sha256(struct.pack(">II", *image.size))
    digest.update(image.mode.encode("ascii") + b"\0")
    digest.update(image.convert("RGB").tobytes())
    return digest.hexdigest()
