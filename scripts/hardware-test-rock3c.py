"""Preview a Spectra 6 calibration card or send a single frame to the ROCK 3C panel."""

import argparse
import math
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from paperboard.config import MIN_WAVESHARE_REFRESH_SECONDS, load_config
from paperboard.drivers.waveshare_epd3in6e import SPECTRA6_CODES, SPECTRA6_COLORS, WaveshareDisplay

BLACK, WHITE, YELLOW, RED, BLUE, GREEN = SPECTRA6_COLORS
DEFAULT_OUTPUT = Path("output/phase0-test-card.png")


def _header(draw: ImageDraw.ImageDraw) -> None:
    draw.polygon([(24, 22), (62, 22), (62, 48), (88, 48), (88, 86), (24, 86)], fill=BLACK)
    draw.polygon([(68, 22), (88, 42), (68, 42)], fill=RED)
    for y, end in ((55, 76), (66, 63)):
        draw.rectangle((36, y, end, y + 4), fill=WHITE)
    draw.text(
        (104, 30),
        "PAPERBOARD",
        fill=BLACK,
        font=ImageFont.load_default(73),
        anchor="lt",
        stroke_width=2,
    )
    draw.rectangle((24, 105, 575, 108), fill=BLACK)
    face = ImageFont.load_default(17)
    draw.text((24, 124), "SPECTRA 6    /    COLOR CHECK", font=face, fill=BLACK, anchor="lt")
    draw.text((576, 124), "600 x 400", font=face, fill=BLACK, anchor="rt")


def _swatches(draw: ImageDraw.ImageDraw) -> None:
    labels = ("BLACK", "WHITE", "YELLOW", "RED", "BLUE", "GREEN")
    font = ImageFont.load_default(15)
    for index, (color, label) in enumerate(zip(SPECTRA6_COLORS, labels, strict=True)):
        x = 24 + 93 * index
        ink = WHITE if color in (BLACK, BLUE) else BLACK
        draw.rectangle((x, 154, x + 86, 256), fill=color, outline=BLACK, width=2)
        draw.text((x + 10, 165), f"0x{SPECTRA6_CODES[index]:X}", font=font, fill=ink, anchor="lt")
        draw.text((x + 43, 270), label, font=font, fill=BLACK, anchor="mt")


def make_card() -> Image.Image:
    """Use hard text edges so the only halftone pattern is the grayscale ramp."""
    image = Image.new("RGB", WaveshareDisplay.size, WHITE)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    _header(draw)
    _swatches(draw)
    ramp = Image.linear_gradient("L").transpose(Image.Transpose.ROTATE_90).resize((552, 21))
    image.paste(ramp.convert("1", dither=Image.Dither.FLOYDSTEINBERG), (24, 302))
    for i in range(25):
        x = 24 + round(551 * i / 24)
        draw.line((x, 326, x, 334 if i % 6 == 0 else 329), fill=BLACK)
    face = ImageFont.load_default(18)
    draw.rectangle((24, 361, 37, 374), fill=GREEN, outline=BLACK, width=2)
    draw.text((49, 361), "ROCK 3C    /    SPI3.0", font=face, fill=BLACK, anchor="lt")
    draw.text((576, 361), "4 MHz    /    MODE 0", font=face, fill=BLACK, anchor="rt")
    # Pillow can still antialias the bold stroke in monochrome font mode.
    return image.point(lambda level: 255 if level >= 128 else 0)


def _refresh(image: Image.Image, timeout: float) -> None:
    import fcntl

    config = load_config().display
    panel = WaveshareDisplay(config.hardware, busy_timeout_seconds=timeout)
    interval = max(MIN_WAVESHARE_REFRESH_SECONDS, config.min_refresh_interval_seconds)
    # Serialize separate invocations and keep a cooldown even after a failed refresh.
    stamp = Path(__file__).resolve().parents[1] / "data" / "phase0-refresh"
    stamp.parent.mkdir(exist_ok=True)
    with stamp.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info = stamp.stat()
        remaining = interval - (time.time() - info.st_mtime)
        if info.st_size and remaining > 0:
            raise SystemExit(f"Panel cooldown active. Retry in {math.ceil(remaining)} seconds.")
        try:
            panel.initialize()
            if not info.st_size:
                lock.write("1")
                lock.flush()
            stamp.touch()
            panel.display(image)
        finally:
            try:
                panel.sleep()
            finally:
                panel.close()
                stamp.touch()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Save a preview without hardware")
    parser.add_argument("--output", type=Path, help=f"PNG path (dry-run default {DEFAULT_OUTPUT})")
    parser.add_argument("--clear-white", action="store_true", help="Use a solid white frame")
    parser.add_argument("--timeout", type=float, default=45.0, help="BUSY timeout in seconds")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    image = Image.new("RGB", WaveshareDisplay.size, WHITE) if args.clear_white else make_card()
    output = args.output or (DEFAULT_OUTPUT if args.dry_run else None)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        image.save(output, format="PNG")
        print(f"Saved {image.width}x{image.height} PNG to {output}")
    if not args.dry_run:
        _refresh(image, args.timeout)


if __name__ == "__main__":
    main()
