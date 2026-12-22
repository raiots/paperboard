"""Display driver factory keeping hardware imports lazy."""

from paperboard.config import DisplayConfig
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.drivers.virtual import VirtualDisplay
from paperboard.drivers.waveshare_epd3in6e import WaveshareDisplay


def create_display_driver(config: DisplayConfig) -> DisplayDriver:
    """Create the configured display driver without initializing hardware."""
    if config.mode == DisplayMode.WAVESHARE:
        return WaveshareDisplay(config.hardware, rotation=config.rotation)
    return VirtualDisplay((config.width, config.height), config.preview_path)
