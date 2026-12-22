"""A built-in welcome card for checking panel geometry and color reproduction."""

from PIL import Image, ImageDraw, ImageFont

from paperboard.renderer.palette import SPECTRA_6_COLORS


def render_welcome_frame(size: tuple[int, int] = (600, 400), mode: str = "virtual") -> Image.Image:
    """Draw on a fixed design grid so smaller previews preserve the complete layout."""
    card = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(card)
    draw.fontmode = "1"
    small = ImageFont.load_default(size=16)
    for y in (31, 38, 45):
        draw.polygon([(30, y + 4), (37, y), (56, y), (49, y + 4)], "red")
    draw.text((66, 40), "E INK SPECTRA 6", "black", small, anchor="lm")
    metadata = f"{mode.upper()[:16]}    /    {size[0]} x {size[1]} PX"
    draw.text((570, 40), metadata, "black", small, anchor="rm")
    draw.line((30, 69, 569, 69), "black", 2)

    title = ImageFont.load_default(size=83)
    draw.text((300, 148), "PAPERBOARD", "black", title, anchor="mm")
    subtitle = ImageFont.load_default(size=25)
    draw.text((300, 214), "Programmable Physical Display Terminal", "black", subtitle, anchor="mm")

    names = ("BLACK", "WHITE", "YELLOW", "RED", "BLUE", "GREEN")
    label = ImageFont.load_default(size=13)
    for index, (color, name) in enumerate(zip(SPECTRA_6_COLORS, names, strict=True)):
        x = 30 + index * 91
        outline = "black" if name == "WHITE" else None
        draw.rectangle((x, 278, x + 84, 340), color, outline=outline)
        draw.text((x + 42, 361), name, "black", label, anchor="mm")

    return card.resize(size, Image.Resampling.NEAREST)
