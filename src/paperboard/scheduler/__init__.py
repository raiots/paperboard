"""Serialize schedule mutations, rendering, retries and display submission."""

import logging
from datetime import datetime
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from PIL import Image

from paperboard.config import MIN_WAVESHARE_REFRESH_SECONDS, AppConfig
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.core.pipeline import DisplayPipeline, DisplayResult
from paperboard.renderer.test_card import render_welcome_frame
from paperboard.scenes import create_default_scene_registry
from paperboard.scheduler.manager import SceneScheduler, Selection
from paperboard.storage import StateStore

__all__ = ["DisplayController", "ProviderCache", "SceneScheduler", "Selection"]


class ProviderCache(Protocol):
    def statuses(self) -> list[Any]: ...


class _LivePipeline(DisplayPipeline):
    """Change the validated interval in place, preserving lock and cooldown history."""

    def set_interval(self, seconds: int) -> None:
        if self._driver.mode == DisplayMode.WAVESHARE and seconds < MIN_WAVESHARE_REFRESH_SECONDS:
            raise ValueError("Unsafe hardware refresh interval")
        with self._lock:
            self._min_refresh_interval_seconds = seconds


class DisplayController:
    def __init__(
        self,
        config: AppConfig,
        driver: DisplayDriver,
        providers: ProviderCache | None,
        state_path: Path,
        cooldown_path: Path | None,
    ) -> None:
        self.config = config
        self.driver = driver
        self.providers = providers
        self.scheduler = SceneScheduler(
            config, create_default_scene_registry(), StateStore(state_path)
        )
        self.pipeline = _LivePipeline(
            driver,
            config.display.min_refresh_interval_seconds,
            cooldown_path=cooldown_path,
            rotation=config.display.rotation,
        )
        saved = self.scheduler.display_rotation
        if saved is not None:
            self.config.display.rotation = saved
            self.pipeline.set_rotation(saved)
        self.lock = RLock()
        self.last: Selection | None = None
        self.next_attempt = 0.0
        self.failures = 0

        self.pending = False

    def render(self, selection: Selection) -> Image.Image:
        return self.render_scene(selection, self.driver.size)

    def render_scene(self, selection: Selection, size: tuple[int, int]) -> Image.Image:
        scene = self.scheduler.registry.get(selection.scene)
        data: dict[str, Any] = {}
        collect = getattr(self.providers, "collect_data", None)
        if collect:
            try:
                data.update(collect(scene.required_providers))
            except Exception:
                logging.exception("Cannot read cached provider data")
        if not data.get("clock"):
            now = datetime.now(ZoneInfo(self.config.timezone))
            data["clock"] = dict(
                time=now.strftime("%H:%M"), date=now.date().isoformat(), weekday=now.strftime("%A")
            )
        data["request"] = selection.temporary.payload if selection.temporary else {}
        try:
            return scene.render(data, size)
        except Exception:
            logging.exception("Scene render failed")
            return render_welcome_frame(size, self.config.display.mode.value)

    def start(self) -> None:
        with self.lock:
            if self.driver.mode == DisplayMode.VIRTUAL:
                self.refresh()
            else:
                self.defer()

    def defer(self) -> None:
        self.pending = True
        self.last = self.scheduler.current()
        self.next_attempt = monotonic() + self.config.display.default_refresh_interval_seconds

    def configure(self, config: AppConfig) -> None:
        with self.lock:
            rotation_changed = config.display.rotation != self.config.display.rotation
            self.pipeline.set_interval(config.display.min_refresh_interval_seconds)
            if rotation_changed:
                self.scheduler.set_display_rotation(config.display.rotation)
                self.pipeline.set_rotation(config.display.rotation)
                self.pending = True
            self.config.display = config.display
            if config.timezone != self.config.timezone:
                set_tz = getattr(self.providers, "set_timezone", None)
                if callable(set_tz):
                    set_tz(config.timezone)
            self.config.timezone = config.timezone
            self.config.schedule = config.schedule
            self.next_attempt = monotonic() + config.display.default_refresh_interval_seconds
            if rotation_changed or (self.pending and self.pipeline.snapshot().last_refresh_at):
                self.next_attempt = 0

    def tick(self) -> None:
        with self.lock:
            if self.scheduler.current() != self.last or monotonic() >= self.next_attempt:
                self.refresh()

    def refresh(self) -> DisplayResult:
        with self.lock:
            selected = self.scheduler.current()
            frame = self.render(selected)
            # A provider snapshot or image decode may outlive a short override.
            current = self.scheduler.current()
            if current != selected:
                selected = current
                frame = self.render(selected)
            result = self.pipeline.submit_frame(frame)
            self.last = selected
            self.pending = result.status in ("error", "rate_limited")
            delay: float = self.config.display.default_refresh_interval_seconds
            if result.status == "error":
                self.failures = min(8, self.failures + 1)
                delay = min(delay, 2**self.failures)
            elif result.status == "rate_limited":
                delay = result.retry_after_seconds or 1
            else:
                self.failures = 0
            self.next_attempt = monotonic() + delay
            return result
