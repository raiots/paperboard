"""Hardware-free checks for the ROCK 3C transport and Spectra 6 panel."""

import sys
from collections.abc import Sequence
from importlib import reload
from unittest.mock import Mock, call

import pytest
from PIL import Image

from paperboard.config import HardwarePinConfig
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.drivers import waveshare_bus, waveshare_epd3in6e
from paperboard.drivers.waveshare_epd3in6e import WaveshareDisplay, pack_spectra6_buffer

INIT = [
    ("aa", "495520080918"),
    ("01", "3f"),
    ("00", "5f69"),
    ("05", "401f1f2c"),
    ("08", "6f1f1f22"),
    ("06", "6f1f1717"),
    ("03", "00540044"),
    ("60", "0200"),
    ("30", "08"),
    ("50", "3f"),
    ("61", "01900258"),
    ("e3", "2f"),
    ("84", "01"),
]
READY = [("busy", True), ("delay", 0.2)]
DOWN = [("reset", False), ("dc", False), ("power", False)]


class FakeBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, bool | float]] = []
        self.commands: list[tuple[str, list[bytes]]] = []
        self.idle = True
        self.dc = False
        self.now = 0.0

    def delay(self, seconds: float) -> None:
        self.events.append(("delay", seconds))
        self.now += seconds

    def open(self) -> None:
        self.events.append(("open", True))

    def close(self) -> None:
        self.events.append(("close", True))

    def set_reset(self, high: bool) -> None:
        self.events.append(("reset", high))

    def set_dc(self, high: bool) -> None:
        self.dc = high
        self.events.append(("dc", high))

    def set_power(self, high: bool) -> None:
        self.events.append(("power", high))

    def read_busy(self) -> bool:
        self.events.append(("busy", self.idle))
        return self.idle

    def write_spi(self, data: bytes | bytearray | Sequence[int]) -> None:
        if self.dc:
            self.commands[-1][1].append(bytes(data))
        else:
            self.commands.append((bytes(data).hex(), []))

    def timing(self) -> list[tuple[str, bool | float]]:
        return [e for e in self.events if e[0] != "dc"]

    def registers(self) -> list[tuple[str, str]]:
        return [(cmd, b"".join(parts).hex()) for cmd, parts in self.commands]


@pytest.fixture
def panel() -> tuple[DisplayDriver, FakeBus]:
    bus = FakeBus()
    driver = WaveshareDisplay(
        bus=bus, sleep_fn=bus.delay, monotonic_fn=lambda: bus.now, busy_timeout_seconds=0.011
    )
    return driver, bus


def test_lazy_imports(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("spidev", "gpiod"):
        monkeypatch.setitem(sys.modules, name, None)
    reload(waveshare_bus)
    driver = reload(waveshare_epd3in6e).WaveshareDisplay()
    driver.sleep()
    driver.close()
    with pytest.raises(ModuleNotFoundError):
        driver.initialize()


def test_init(panel: tuple[DisplayDriver, FakeBus]) -> None:
    driver, bus = panel
    assert driver.mode == DisplayMode.WAVESHARE and driver.size == (600, 400)
    driver.initialize()
    driver.initialize()
    assert bus.registers() == INIT
    assert bus.timing() == [
        ("open", True),
        ("power", True),
        ("reset", True),
        ("delay", 0.02),
        ("reset", False),
        ("delay", 0.002),
        ("reset", True),
        ("delay", 0.02),
        *READY,
        ("delay", 0.03),
        *READY,
    ]


def test_native_packing_and_landscape_rotation() -> None:
    row = bytes.fromhex("000000 ffffff ffff00 ff0000 0000ff 00ff00") + bytes(394 * 3)
    portrait = Image.frombytes("RGB", (400, 600), row * 600)
    expected = (bytes.fromhex("012356") + bytes(197)) * 600
    assert len(expected) == 120_000
    assert pack_spectra6_buffer(portrait) == expected
    assert pack_spectra6_buffer(portrait.rotate(-90, expand=True)) == expected
    with pytest.raises(ValueError):
        pack_spectra6_buffer(Image.new("RGB", (600, 401)))


def test_dither_uses_only_panel_colors() -> None:
    data = pack_spectra6_buffer(Image.new("RGB", (600, 400), "gray"))
    codes = {n for b in set(data) for n in (b >> 4, b & 15)}
    assert {0, 1} <= codes <= {0, 1, 2, 3, 5, 6}


def test_rotation_reverses_native_and_landscape_pixels() -> None:
    portrait = Image.new("RGB", (400, 600), "white")
    portrait.putpixel((0, 0), (255, 0, 0))
    portrait.putpixel((399, 599), (0, 0, 255))
    portrait.putpixel((399, 0), (255, 255, 0))
    portrait.putpixel((0, 599), (0, 255, 0))
    middle = bytes([0x11]) * (200 * 598)
    row = bytes([0x11]) * 198
    for frame in (portrait, portrait.rotate(-90, expand=True)):
        standard = pack_spectra6_buffer(frame, 0)
        flipped = pack_spectra6_buffer(frame, 180)
        assert standard == b"\x31" + row + b"\x12" + middle + b"\x61" + row + b"\x15"
        assert flipped == b"\x51" + row + b"\x16" + middle + b"\x21" + row + b"\x13"


def test_live_rotation_applies_to_spi_buffer() -> None:
    bus = FakeBus()
    driver = WaveshareDisplay(bus=bus, sleep_fn=bus.delay)
    frame = Image.new("RGB", (600, 400), "white")
    frame.putpixel((0, 0), (255, 0, 0))
    driver.set_rotation(180)
    with pytest.raises(ValueError, match="Rotation"):
        driver.set_rotation(90)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="Rotation"):
        pack_spectra6_buffer(frame, 45)  # ty: ignore[invalid-argument-type]
    driver.display(frame)
    assert b"".join(dict(bus.commands)["10"]) == pack_spectra6_buffer(frame, 180)


def test_display_and_sleep(panel: tuple[DisplayDriver, FakeBus]) -> None:
    driver, bus = panel
    frame = Image.new("RGB", (600, 400), "blue")
    driver.display(frame)
    refresh = [("04", ""), ("06", "6f1f1727"), ("12", "00"), ("02", "00")]
    assert bus.registers() == [*INIT, ("10", "55" * 120_000), *refresh]
    assert list(map(len, bus.commands[len(INIT)][1])) == [4096] * 29 + [1216]
    assert bus.timing()[-7:] == [*READY, ("delay", 0.2), *READY, *READY]
    driver.sleep()
    driver.sleep()
    assert bus.commands[-1] == ("07", [b"\xa5"])
    assert bus.events[-4:] == [("delay", 2.0), *DOWN]
    bus.commands.clear()
    driver.display(frame)
    assert bus.registers()[: len(INIT)] == INIT
    assert bus.events.count(("power", True)) == 2
    assert bus.events.count(("open", True)) == 1
    driver.close()
    driver.close()
    assert bus.events[-4:] == [*DOWN, ("close", True)]
    assert bus.events.count(("close", True)) == 1


def test_timeout(panel: tuple[DisplayDriver, FakeBus]) -> None:
    driver, bus = panel
    bus.idle = False
    with pytest.raises(TimeoutError, match="BUSY"):
        driver.initialize()
    assert bus.events.count(("delay", 0.005)) == 3
    assert bus.events[-3:] == DOWN
    assert not bus.commands


def test_display_busy_timeout_powers_down_without_deep_sleep() -> None:
    now = 0.0
    bus = FakeBus()

    def advance(seconds: float) -> None:
        nonlocal now
        now += seconds
        bus.events.append(("delay", seconds))

    original_write = bus.write_spi

    def stall_after_refresh(data: bytes | bytearray | Sequence[int]) -> None:
        original_write(data)
        if not bus.dc and bytes(data) == b"\x12":
            bus.idle = False

    bus.write_spi = stall_after_refresh  # type: ignore[method-assign]
    driver = WaveshareDisplay(
        bus=bus, busy_timeout_seconds=0.015, sleep_fn=advance, monotonic_fn=lambda: now
    )
    with pytest.raises(TimeoutError, match="BUSY"):
        driver.display(Image.new("RGB", (600, 400), "white"))
    assert bus.events[-3:] == DOWN
    commands_after_timeout = len(bus.commands)
    driver.sleep()
    assert len(bus.commands) == commands_after_timeout
    assert all(code != "07" for code, _ in bus.commands)


def test_linux_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    gpio, spi = Mock(), Mock()
    monkeypatch.setitem(sys.modules, "gpiod", gpio)
    monkeypatch.setitem(sys.modules, "spidev", Mock(SpiDev=Mock(return_value=spi)))
    main, other = Mock(), Mock()
    gpio.request_lines.side_effect = [main, other]
    bus = waveshare_bus.LinuxEpdBus(
        HardwarePinConfig(dc_chip="/dev/gpiochip3", busy_chip="gpiochip2")
    )
    bus.open()
    spi.open.assert_called_once_with(3, 0)
    assert (spi.mode, spi.max_speed_hz) == (0, 4_000_000)
    assert [(c.args[0], set(c.kwargs["config"])) for c in gpio.request_lines.call_args_list] == [
        ("/dev/gpiochip3", {1, 3, 17}),
        ("/dev/gpiochip2", {10}),
    ]
    bus.set_power(True)
    main.set_value.assert_called_once_with(3, gpio.line.Value.ACTIVE)
    other.get_value.return_value = gpio.line.Value.INACTIVE
    assert not bus.read_busy()
    other.get_value.assert_called_once_with(10)
    bus.write_spi(bytes(4096) + b"abc")
    assert spi.writebytes2.call_args_list == [call(bytes(4096)), call(b"abc")]
    bus.close()
    bus.close()
    for closer in (main.release, other.release, spi.close):
        closer.assert_called_once_with()
