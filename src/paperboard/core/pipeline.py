"""Serialize driver access and publish only completed frames."""

from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict

from paperboard.config import MIN_WAVESHARE_REFRESH_SECONDS
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.core.cooldown import CooldownHandle, RefreshCooldownGuard
from paperboard.renderer.palette import compute_frame_hash, prepare_frame


class DisplayResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["displayed", "skipped_duplicate", "rate_limited", "error"]
    frame_hash: str
    retry_after_seconds: float | None = None
    error: str | None = None


class PipelineSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    last_frame_hash: str | None
    last_refresh_at: datetime | None
    refresh_count: int
    last_error: str | None
    preview_available: bool


class DisplayPipeline:
    """Own one driver's refresh lock, safety window and successful frame history."""

    def __init__(
        self,
        driver: DisplayDriver,
        min_refresh_interval_seconds: int,
        monotonic_fn: Callable[[], float] = monotonic,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
        cooldown_path: Path | None = None,
        wall_clock_fn: Callable[[], float] | None = None,
        rotation: Literal[0, 180] = 0,
    ) -> None:
        if (
            driver.mode == DisplayMode.WAVESHARE
            and min_refresh_interval_seconds < MIN_WAVESHARE_REFRESH_SECONDS
        ):
            raise ValueError("waveshare mode requires min_refresh_interval_seconds >= 180")
        if min_refresh_interval_seconds < 0:
            raise ValueError("Refresh interval cannot be negative")
        self._driver = driver
        self._min_refresh_interval_seconds = min_refresh_interval_seconds
        self._monotonic = monotonic_fn
        self._now = now_fn
        self._cooldown = (
            RefreshCooldownGuard(cooldown_path, wall_clock_fn)
            if cooldown_path is not None and wall_clock_fn is not None
            else RefreshCooldownGuard(cooldown_path)
            if cooldown_path is not None
            else None
        )
        self._lock = Lock()
        self._rotation: Literal[0, 180] = 0
        if rotation:
            self.set_rotation(rotation)
        self._last_displayed_rotation: int | None = None
        self._last_frame_hash: str | None = None
        self._last_refresh_monotonic: float | None = None
        self._last_refresh_at: datetime | None = None
        self._refresh_count = 0
        self._last_png_bytes: bytes | None = None
        self._last_error: str | None = None

    def set_rotation(self, rotation: Literal[0, 180]) -> None:
        if rotation not in (0, 180):
            raise ValueError("Rotation must be 0 or 180 degrees")
        with self._lock:
            set_rotation = getattr(self._driver, "set_rotation", None)
            if callable(set_rotation):
                set_rotation(rotation)
            self._rotation = rotation

    def submit_frame(
        self,
        frame: Image.Image,
        *,
        fit: Literal["cover", "contain"] = "cover",
        dither: bool = True,
        force: bool = False,
    ) -> DisplayResult:
        quantized = prepare_frame(frame, self._driver.size, fit, dither)
        frame_hash = compute_frame_hash(quantized)
        with self._lock:
            guard_ctx = self._cooldown.locked() if self._cooldown is not None else nullcontext(None)
            with guard_ctx as persisted:
                if (
                    not force
                    and frame_hash == self._last_frame_hash
                    and self._rotation == self._last_displayed_rotation
                ):
                    return DisplayResult(status="skipped_duplicate", frame_hash=frame_hash)
                # Force affects deduplication only. All drivers honor their full cooldown.
                remaining = self._remaining_cooldown(persisted)
                if remaining > 0:
                    return DisplayResult(
                        status="rate_limited",
                        frame_hash=frame_hash,
                        retry_after_seconds=round(remaining, 3),
                    )
                return self._display_locked(quantized, frame_hash, persisted)

    def _remaining_cooldown(self, persisted: CooldownHandle | None) -> float:
        remaining = 0.0
        if self._last_refresh_monotonic is not None:
            elapsed = self._monotonic() - self._last_refresh_monotonic
            remaining = max(remaining, self._min_refresh_interval_seconds - elapsed)
        if persisted is not None:
            remaining = max(
                remaining, persisted.remaining_seconds(self._min_refresh_interval_seconds)
            )
        return remaining

    def _display_locked(
        self, frame: Image.Image, frame_hash: str, persisted: CooldownHandle | None
    ) -> DisplayResult:
        with BytesIO() as buffer:
            frame.save(buffer, format="PNG")
            png = buffer.getvalue()
        error = None
        try:
            self._driver.initialize()
            if persisted is not None:
                persisted.mark_refreshed()
            self._driver.display(frame)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        finally:
            try:
                self._driver.sleep()
            except Exception as exc:
                error = f"{error}; sleep: {exc}" if error else f"sleep: {exc}"

        self._last_error = error
        if error is not None:
            # Timeout or failed sleep may follow a physical refresh; panel state is unknown.
            if self._driver.mode == DisplayMode.WAVESHARE:
                self._last_refresh_monotonic = self._monotonic()
                self._last_frame_hash = None
                if persisted is not None:
                    persisted.mark_refreshed()
            return DisplayResult(status="error", frame_hash=frame_hash, error=error)

        self._last_frame_hash = frame_hash
        self._last_displayed_rotation = self._rotation
        self._last_refresh_monotonic = self._monotonic()
        self._last_refresh_at = self._now()
        self._refresh_count += 1
        self._last_png_bytes = png
        if persisted is not None:
            persisted.mark_refreshed()
        return DisplayResult(status="displayed", frame_hash=frame_hash)

    def preview(self) -> tuple[bytes | None, str | None]:
        """Read the bytes and matching hash in a single critical section."""
        with self._lock:
            return self._last_png_bytes, self._last_frame_hash

    def preview_png_bytes(self) -> bytes | None:
        return self.preview()[0]

    def snapshot(self) -> PipelineSnapshot:
        with self._lock:
            return PipelineSnapshot(
                last_frame_hash=self._last_frame_hash,
                last_refresh_at=self._last_refresh_at,
                refresh_count=self._refresh_count,
                last_error=self._last_error,
                preview_available=self._last_png_bytes is not None,
            )

    def close(self) -> None:
        with self._lock:
            self._driver.close()
