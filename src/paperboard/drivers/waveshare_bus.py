"""Lazy Linux SPI and GPIO transport for Waveshare displays."""

from collections.abc import Sequence
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
from typing import Any, Protocol

from paperboard.config import HardwarePinConfig

SPI_CHUNK_SIZE = 4096


class EpdBus(Protocol):
    """Raw pin levels, including the active-low BUSY input."""

    def open(self) -> None: ...
    def close(self) -> None: ...
    def set_reset(self, high: bool) -> None: ...
    def set_dc(self, high: bool) -> None: ...
    def set_power(self, high: bool) -> None: ...
    def read_busy(self) -> bool: ...
    def write_spi(self, data: bytes | bytearray | Sequence[int]) -> None: ...


def _pin(chip: str, line: int) -> tuple[str, int]:
    return str(Path("/dev") / chip), line


class LinuxEpdBus:
    """Use one v2 line request per chip and hardware chip select on SPI."""

    def __init__(self, pins: HardwarePinConfig) -> None:
        self._spi_address = (pins.spi_bus, pins.spi_device)
        self._reset = _pin(pins.rst_chip, pins.rst_line)
        self._dc = _pin(pins.dc_chip, pins.dc_line)
        self._power = _pin(pins.power_chip, pins.power_line)
        self._busy = _pin(pins.busy_chip, pins.busy_line)
        self._requests: dict[str, Any] = {}
        self._spi: Any = None
        self._value: Any = None
        self._resources = ExitStack()

    def open(self) -> None:
        if self._spi is not None:
            return
        gpio = import_module("gpiod")
        spi = import_module("spidev").SpiDev()
        self._value = gpio.line.Value
        direction = gpio.line.Direction
        configs: dict[str, dict[int, Any]] = {}
        for pin in (self._reset, self._dc, self._power, self._busy):
            chip, offset = pin
            lines = configs.setdefault(chip, {})
            if offset in lines:
                raise ValueError(f"Duplicate GPIO line {chip}:{offset}")
            lines[offset] = gpio.LineSettings(
                direction=direction.INPUT if pin == self._busy else direction.OUTPUT
            )

        requests = {}
        with ExitStack() as stack:
            spi.open(*self._spi_address)
            stack.callback(spi.close)
            spi.max_speed_hz = 4_000_000
            spi.mode = 0
            for chip, config in configs.items():
                request = gpio.request_lines(chip, consumer="paperboard", config=config)
                stack.callback(request.release)
                requests[chip] = request
            self._resources = stack.pop_all()
        self._requests = requests
        self._spi = spi

    def close(self) -> None:
        self._spi = None
        self._requests.clear()
        self._resources.close()

    def _set(self, pin: tuple[str, int], high: bool) -> None:
        chip, offset = pin
        value = self._value.ACTIVE if high else self._value.INACTIVE
        self._requests[chip].set_value(offset, value)

    def set_reset(self, high: bool) -> None:
        self._set(self._reset, high)

    def set_dc(self, high: bool) -> None:
        self._set(self._dc, high)

    def set_power(self, high: bool) -> None:
        self._set(self._power, high)

    def read_busy(self) -> bool:
        chip, offset = self._busy
        return self._requests[chip].get_value(offset) == self._value.ACTIVE

    def write_spi(self, data: bytes | bytearray | Sequence[int]) -> None:
        for start in range(0, len(data), SPI_CHUNK_SIZE):
            self._spi.writebytes2(bytes(data[start : start + SPI_CHUNK_SIZE]))
