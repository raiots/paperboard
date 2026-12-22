"""Waveshare 3.6-inch e-Paper HAT+ (E), 400 x 600 native orientation."""

import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Literal

from PIL import Image

from paperboard.config import HardwarePinConfig
from paperboard.contracts import DisplayMode
from paperboard.drivers.waveshare_bus import SPI_CHUNK_SIZE, EpdBus, LinuxEpdBus

_LOG = logging.getLogger(__name__)
_LOGICAL_SIZE = (600, 400)
_NATIVE_SIZE = (400, 600)
SPECTRA6_COLORS = ("#000000", "#ffffff", "#ffff00", "#ff0000", "#0000ff", "#00ff00")
SPECTRA6_CODES = bytes([0, 1, 2, 3, 5, 6])
_NIBBLES = SPECTRA6_CODES.ljust(256, b"\x00")
_INIT = (
    (0xAA, b"\x49\x55\x20\x08\x09\x18"),
    (0x01, b"\x3f"),
    (0x00, b"\x5f\x69"),
    (0x05, b"\x40\x1f\x1f\x2c"),
    (0x08, b"\x6f\x1f\x1f\x22"),
    (0x06, b"\x6f\x1f\x17\x17"),
    (0x03, b"\x00\x54\x00\x44"),
    (0x60, b"\x02\x00"),
    (0x30, b"\x08"),
    (0x50, b"\x3f"),
    (0x61, b"\x01\x90\x02\x58"),
    (0xE3, b"\x2f"),
    (0x84, b"\x01"),
)


def _validate_rotation(rotation: int) -> None:
    if rotation not in (0, 180):
        raise ValueError("Rotation must be 0 or 180 degrees")


def pack_spectra6_buffer(frame: Image.Image, rotation: Literal[0, 180] = 0) -> bytes:
    """Dither in panel order and pack left pixels into the high nibbles."""
    _validate_rotation(rotation)
    if frame.size == _LOGICAL_SIZE:
        frame = frame.rotate(90 + rotation, expand=True)
    elif frame.size != _NATIVE_SIZE:
        raise ValueError("Expected a 600x400 or 400x600 frame")
    elif rotation:
        frame = frame.rotate(180)
    palette = Image.new("P", (1, 1))
    palette.putpalette(bytes.fromhex("".join(color[1:] for color in SPECTRA6_COLORS)))
    indexed = frame.convert("RGB").quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)
    return indexed.point(_NIBBLES).tobytes("raw", "P;4")


class WaveshareDisplay:
    """Serialize panel operations. The caller owns refresh policy and calls sleep after use."""

    mode = DisplayMode.WAVESHARE
    size = _LOGICAL_SIZE

    def __init__(
        self,
        pins: HardwarePinConfig | None = None,
        *,
        rotation: Literal[0, 180] = 0,
        bus: EpdBus | None = None,
        busy_timeout_seconds: float = 45.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(busy_timeout_seconds) or busy_timeout_seconds <= 0:
            raise ValueError("BUSY timeout must be finite and positive")
        self._bus = bus if bus is not None else LinuxEpdBus(pins or HardwarePinConfig())
        self._timeout = busy_timeout_seconds
        self._delay = sleep_fn
        self._now = monotonic_fn
        self._lock = threading.Lock()
        self.set_rotation(rotation)
        self._opened = False
        self._awake = False

    def set_rotation(self, rotation: Literal[0, 180]) -> None:
        _validate_rotation(rotation)
        with self._lock:
            self._rotation = rotation

    def _wait_busy(self) -> None:
        deadline = self._now() + self._timeout
        while not self._bus.read_busy():
            if self._now() >= deadline:
                raise TimeoutError(f"Panel BUSY for {self._timeout:g} seconds")
            self._delay(0.005)
        self._delay(0.2)

    def _command(self, command: int, data: bytes = b"") -> None:
        self._bus.set_dc(False)
        self._bus.write_spi(bytes([command]))
        if data:
            self._bus.set_dc(True)
            for start in range(0, len(data), SPI_CHUNK_SIZE):
                self._bus.write_spi(data[start : start + SPI_CHUNK_SIZE])

    def initialize(self) -> None:
        with self._lock:
            self._initialize()

    def _initialize(self) -> None:
        if self._awake:
            return
        if not self._opened:
            self._bus.open()
            self._opened = True
        try:
            self._bus.set_power(True)
            for level, duration in ((True, 0.02), (False, 0.002), (True, 0.02)):
                self._bus.set_reset(level)
                self._delay(duration)
            self._wait_busy()
            self._delay(0.03)
            for command, data in _INIT:
                self._command(command, data)
            self._wait_busy()
            self._awake = True
        except BaseException:
            self._power_down()
            raise

    def display(self, frame: Image.Image) -> None:
        with self._lock:
            self._initialize()
            try:
                self._command(0x10, pack_spectra6_buffer(frame, self._rotation))
                self._command(0x04)
                self._wait_busy()
                self._command(0x06, b"\x6f\x1f\x17\x27")
                self._delay(0.2)
                self._command(0x12, b"\x00")
                self._wait_busy()
                self._command(0x02, b"\x00")
                self._wait_busy()
            except BaseException:
                self._power_down()
                raise

    def _power_down(self) -> None:
        self._awake = False
        for setter in (self._bus.set_reset, self._bus.set_dc, self._bus.set_power):
            try:
                setter(False)
            except Exception:
                _LOG.exception("Failed to lower panel control line")

    def sleep(self) -> None:
        with self._lock:
            if self._awake:
                try:
                    self._command(0x07, b"\xa5")
                    self._delay(2.0)
                finally:
                    self._power_down()

    def close(self) -> None:
        with self._lock:
            if self._opened:
                self._opened = False
                self._power_down()
                try:
                    self._bus.close()
                except Exception:
                    _LOG.exception("Failed to close panel bus")
