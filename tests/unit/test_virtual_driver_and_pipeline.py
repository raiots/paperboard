"""File publication, serialization, driver recovery and refresh safety tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Barrier
from time import sleep
from unittest.mock import patch

import pytest
from PIL import Image

from paperboard.contracts import DisplayMode
from paperboard.core.pipeline import DisplayPipeline
from paperboard.drivers.virtual import VirtualDisplay
from paperboard.renderer.palette import compute_frame_hash


class FakeDriver:
    size = (32, 24)

    def __init__(self, mode: DisplayMode = DisplayMode.VIRTUAL) -> None:
        self.mode = mode
        self.events: list[str] = []
        self.fail_on: str | None = None

    def _record(self, event: str) -> None:
        self.events.append(event)
        if event == self.fail_on:
            raise RuntimeError(f"{event} failed")

    def initialize(self) -> None:
        self._record("initialize")

    def display(self, frame: Image.Image) -> None:
        self._record("display")
        sleep(0.01)

    def sleep(self) -> None:
        self._record("sleep")

    def close(self) -> None:
        self._record("close")


def test_virtual_display_publishes_atomically(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "preview.png"
    driver = VirtualDisplay(output_path=path)
    assert not path.parent.exists()
    assert driver.latest_png_bytes() is None
    frame = Image.new("RGB", driver.size, "blue")
    driver.display(frame)
    png = path.read_bytes()
    assert driver.latest_png_bytes() == png
    with Image.open(BytesIO(png)) as preview:
        assert preview.format == "PNG"
        assert preview.size == (600, 400)
        assert preview.mode == frame.mode
        assert preview.tobytes() == frame.tobytes()

    with (
        patch("paperboard.drivers.virtual.os.replace", side_effect=OSError("disk full")) as replace,
        pytest.raises(OSError, match="disk full"),
    ):
        driver.display(Image.new("RGB", driver.size, "white"))
    temp, target = replace.call_args.args
    assert Path(temp).parent == path.parent
    assert target == path
    assert list(path.parent.iterdir()) == [path]
    assert path.read_bytes() == driver.latest_png_bytes() == png
    for _ in range(2):
        driver.sleep()
        driver.close()


def test_duplicate_and_cooldown_use_last_success() -> None:
    driver = FakeDriver()
    tick = 0.0
    now = datetime(2026, 1, 1, tzinfo=UTC)
    pipeline = DisplayPipeline(driver, 10, lambda: tick, lambda: now)
    assert pipeline.preview_png_bytes() is None
    assert not pipeline.snapshot().preview_available
    first = pipeline.submit_frame(Image.new("RGB", driver.size, "red"))
    assert first.status == "displayed"
    assert pipeline.snapshot().last_refresh_at == now
    assert pipeline.snapshot().last_frame_hash == first.frame_hash
    assert pipeline.snapshot().preview_available
    with Image.open(BytesIO(pipeline.preview_png_bytes() or b"")) as png:
        assert compute_frame_hash(png) == first.frame_hash
    tick = 0.1234
    duplicate = pipeline.submit_frame(Image.new("RGB", driver.size, (254, 0, 0)), dither=False)
    assert duplicate.status == "skipped_duplicate"
    blue = Image.new("RGB", driver.size, "blue")
    blocked = pipeline.submit_frame(blue)
    assert blocked.status == "rate_limited"
    assert blocked.retry_after_seconds == 9.877
    assert driver.events == ["initialize", "display", "sleep"]
    tick = 10.0
    assert pipeline.submit_frame(blue).status == "displayed"
    assert pipeline.snapshot().refresh_count == 2


def test_physical_limit_applies_even_to_forced_refresh() -> None:
    driver = FakeDriver(DisplayMode.WAVESHARE)
    with pytest.raises(ValueError, match="180"):
        DisplayPipeline(driver, 179)
    tick = 0.0
    pipeline = DisplayPipeline(driver, 180, lambda: tick)
    frame = Image.new("RGB", driver.size)
    assert pipeline.submit_frame(frame).status == "displayed"
    tick = 179.0
    assert pipeline.submit_frame(frame, force=True).retry_after_seconds == 1.0
    tick = 180.0
    assert pipeline.submit_frame(frame, force=True).status == "displayed"
    assert driver.events == ["initialize", "display", "sleep"] * 2


@pytest.mark.parametrize("distinct", [False, True])
def test_concurrent_attempts_recheck_state_inside_lock(distinct: bool) -> None:
    driver = FakeDriver()
    pipeline = DisplayPipeline(driver, 180, lambda: 0)
    barrier = Barrier(8, timeout=5)

    def submit(index: int) -> str:
        frame = Image.new("RGB", driver.size, "white")
        frame.putpixel((index if distinct else 0, 0), (0, 0, 0))
        barrier.wait()
        return pipeline.submit_frame(frame).status

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(submit, range(8)))
    assert statuses.count("displayed") == 1
    assert statuses.count("rate_limited" if distinct else "skipped_duplicate") == 7
    assert driver.events == ["initialize", "display", "sleep"]
    assert pipeline.snapshot().refresh_count == 1


@pytest.mark.parametrize("failure", ["initialize", "display", "sleep"])
def test_failure_preserves_preview_and_recovery_clears_error(failure: str) -> None:
    driver = FakeDriver()
    pipeline = DisplayPipeline(driver, 0)
    pipeline.submit_frame(Image.new("RGB", driver.size))
    previous = pipeline.preview()
    driver.fail_on = failure
    frame = Image.new("RGB", driver.size, "yellow")
    result = pipeline.submit_frame(frame)
    assert result.status == "error"
    assert result.error == pipeline.snapshot().last_error
    assert failure in (result.error or "")
    assert driver.events[-1] == "sleep"
    assert pipeline.preview() == previous
    assert pipeline.snapshot().refresh_count == 1
    driver.fail_on = None
    assert pipeline.submit_frame(frame).status == "displayed"
    assert pipeline.snapshot().last_error is None


def test_failed_physical_sleep_preserves_safety_window() -> None:
    driver = FakeDriver(DisplayMode.WAVESHARE)
    driver.fail_on = "sleep"
    pipeline = DisplayPipeline(driver, 180, lambda: 0)
    frame = Image.new("RGB", driver.size)
    assert pipeline.submit_frame(frame).status == "error"
    assert pipeline.submit_frame(frame, force=True).status == "rate_limited"
    assert pipeline.snapshot().refresh_count == 0
    assert driver.events == ["initialize", "display", "sleep"]


def test_rotation_refreshes_identical_frame_after_cooldown_without_flipping_preview() -> None:
    driver = FakeDriver(DisplayMode.WAVESHARE)
    tick = 0.0
    pipeline = DisplayPipeline(driver, 180, lambda: tick)
    frame = Image.new("RGB", driver.size, "white")
    frame.putpixel((0, 0), (255, 0, 0))
    assert pipeline.submit_frame(frame).status == "displayed"
    preview = pipeline.preview()
    pipeline.set_rotation(180)
    assert pipeline.submit_frame(frame).status == "rate_limited"
    tick = 180.0
    assert pipeline.submit_frame(frame).status == "displayed"
    assert pipeline.preview() == preview
    assert pipeline.submit_frame(frame).status == "skipped_duplicate"
    assert driver.events.count("display") == 2


def test_physical_failure_invalidates_last_frame_hash() -> None:
    driver = FakeDriver(DisplayMode.WAVESHARE)
    tick = 0.0
    pipeline = DisplayPipeline(driver, 180, lambda: tick)
    first = Image.new("RGB", driver.size, "white")
    second = Image.new("RGB", driver.size, "red")
    assert pipeline.submit_frame(first).status == "displayed"
    tick = 180.0
    driver.fail_on = "display"
    assert pipeline.submit_frame(second).status == "error"
    assert pipeline.snapshot().last_frame_hash is None
    tick = 360.0
    driver.fail_on = None
    assert pipeline.submit_frame(first).status == "displayed"


def test_persisted_cooldown_enforces_limit_across_pipeline_instances(tmp_path: Path) -> None:
    wall = 1_700_000_000.0
    lock_path = tmp_path / "waveshare-refresh.lock"
    first = DisplayPipeline(
        FakeDriver(DisplayMode.WAVESHARE),
        180,
        monotonic_fn=lambda: wall,
        cooldown_path=lock_path,
        wall_clock_fn=lambda: wall,
    )
    frame = Image.new("RGB", (600, 400), "white")
    assert first.submit_frame(frame).status == "displayed"

    wall += 60.0
    second = DisplayPipeline(
        FakeDriver(DisplayMode.WAVESHARE),
        180,
        monotonic_fn=lambda: wall,
        cooldown_path=lock_path,
        wall_clock_fn=lambda: wall,
    )
    limited = second.submit_frame(Image.new("RGB", (600, 400), "red"), force=True)
    assert limited.status == "rate_limited"
    assert limited.retry_after_seconds == pytest.approx(120.0, abs=0.01)

    wall += 120.0
    assert second.submit_frame(Image.new("RGB", (600, 400), "red")).status == "displayed"
