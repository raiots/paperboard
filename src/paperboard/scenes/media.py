"""Local photographs, external frames and short notices."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageOps

from paperboard.renderer.fonts import (
    BLACK,
    BLUE,
    GREEN,
    RED,
    WHITE,
    YELLOW,
    label,
    load_font,
    paper,
    swatch,
    wrap_text,
)
from paperboard.renderer.palette import prepare_frame

_ACCENTS = {"red": RED, "blue": BLUE, "green": GREEN, "yellow": YELLOW, "black": BLACK}


class MessageScene:
    name = "message"
    description = "Ambient text notification"
    required_providers = ("clock",)

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        image, draw = paper()
        request = data.get("request") or {}
        accent = _ACCENTS.get(str(request.get("accent")).lower(), BLUE)
        draw.rectangle((30, 29, 42, 370), accent)
        swatch(draw, 67, 37)
        label(draw, 127, 42, 295, request.get("subtitle") or "MESSAGE", 17, True)
        label(draw, 565, 42, 125, (data.get("clock") or {}).get("time") or "", 17, True, right=True)
        label(draw, 67, 104, 500, request.get("title") or "PaperBoard", 40, True)
        draw.line((67, 149, 565, 149), BLACK, 2)
        body = str(request.get("message") or "Waiting for a message")[:4096]
        font = load_font(25, False, not body.isascii())
        for index, line in enumerate(wrap_text(draw, body, font, 498, 5)):
            label(draw, 67, 188 + index * 40, 498, line, 25, font=font)
        return image.resize(size, Image.Resampling.NEAREST)


class PhotoScene:
    name = "photo"
    description = "Photo with optional caption"
    required_providers = ("clock",)

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        request = data.get("request") or {}
        path = Path(str(request.get("image_path") or ""))
        try:
            if path.is_file():
                with Image.open(path) as original:
                    if original.width * original.height > 24_000_000:
                        raise ValueError("Image exceeds pixel limit")
                    fit = "contain" if request.get("fit") == "contain" else "cover"
                    image = prepare_frame(ImageOps.exif_transpose(original), (600, 400), fit)
                if caption := request.get("caption"):
                    draw = ImageDraw.Draw(image)
                    draw.fontmode = "1"
                    draw.rectangle((0, 348, 599, 399), WHITE)
                    label(draw, 26, 374, 548, caption, 20, True)
                return image.resize(size, Image.Resampling.NEAREST)
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
        image, draw = paper()
        label(draw, 35, 160, 530, self.name.upper(), 18, True, BLUE)
        label(draw, 35, 218, 530, "Waiting for an image", 40, True)
        return image.resize(size, Image.Resampling.NEAREST)


class CustomScene(PhotoScene):
    name = "custom"
    description = "External display image"
