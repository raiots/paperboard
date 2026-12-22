"""Resolve schedule intent independently from hardware refresh eligibility."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from threading import RLock
from typing import Any, Literal
from zoneinfo import ZoneInfo

from paperboard.config import AppConfig, ScheduleEntry
from paperboard.scenes import SceneRegistry
from paperboard.storage import StateStore, TemporaryOverride


@dataclass(frozen=True)
class Selection:
    scene: str
    schedule_mode: str
    temporary: TemporaryOverride | None = None

    def metadata(self) -> dict[str, Any]:
        return dict(
            schedule_mode=self.schedule_mode,
            effective_scene=self.scene,
            temporary_active=self.temporary is not None,
            temporary_expires_at=self.temporary.expires_at if self.temporary else None,
        )


class SceneScheduler:
    def __init__(
        self,
        config: AppConfig,
        registry: SceneRegistry,
        store: StateStore,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.config = config
        self.registry = registry
        self.store = store
        self._now = now_fn
        self._lock = RLock()
        self._state = store.load_state()
        registry.disabled.update(self._state.disabled_scenes)
        self.current()

    def now(self) -> datetime:
        now = self._now()
        if now.tzinfo is None:
            now = now.replace(tzinfo=ZoneInfo(self.config.timezone))
        return now.astimezone(UTC)

    def _save(self, **changes: Any) -> None:
        updated = self._state.model_copy(update=changes)
        self.store.save_state(updated)
        self._state = updated

    @property
    def display_rotation(self) -> Literal[0, 180] | None:
        with self._lock:
            return self._state.display_rotation

    def set_display_rotation(self, rotation: Literal[0, 180]) -> None:
        with self._lock:
            self._save(display_rotation=rotation)

    def _active(self, now: datetime) -> TemporaryOverride | None:
        temp = self._state.temporary_override
        if temp and (temp.expires_at <= now or not self.registry.enabled(temp.scene)):
            self._save(temporary_override=None)
            return None
        return temp

    @staticmethod
    def _matches(entry: ScheduleEntry, local: time) -> bool:
        start, end = entry.start, entry.end
        inside = start <= local < end if start < end else local >= start or local < end
        if entry.minute_start is not None and entry.minute_end is not None:
            return inside and entry.minute_start <= local.minute < entry.minute_end
        return inside

    def _automatic(self, now: datetime) -> str:
        local = now.astimezone(ZoneInfo(self.config.timezone)).time()
        for entry in sorted(self.config.schedule, key=lambda item: item.priority, reverse=True):
            if self._matches(entry, local) and self.registry.enabled(entry.scene):
                return entry.scene
        if self.registry.enabled("overview"):
            return "overview"
        return next(item["name"] for item in self.registry.metadata() if item["enabled"])

    def current(self) -> Selection:
        with self._lock:
            now = self.now()
            temp = self._active(now)
            manual = self._state.manual_scene
            if temp:
                return Selection(temp.scene, self._state.schedule_mode, temp.model_copy(deep=True))
            if manual and self.registry.enabled(manual):
                return Selection(manual, "manual")
            return Selection(self._automatic(now), "automatic")

    def _check(self, scene: str) -> None:
        if not self.registry.enabled(scene):
            raise ValueError("Unknown or disabled scene")

    def set_manual(self, scene: str) -> None:
        with self._lock:
            self._check(scene)
            self._save(schedule_mode="manual", manual_scene=scene)

    def resume_automatic(self) -> None:
        with self._lock:
            self._save(schedule_mode="automatic", manual_scene=None, temporary_override=None)

    def set_enabled(self, scene: str, enabled: bool) -> None:
        with self._lock:
            self.registry.get(scene)
            disabled = self.registry.disabled.copy()
            if enabled:
                disabled.discard(scene)
            else:
                disabled.add(scene)
            if all(item["name"] in disabled for item in self.registry.metadata()):
                raise ValueError("At least one scene must remain enabled")
            self._save(disabled_scenes=tuple(sorted(disabled)))
            self.registry.set_enabled(scene, enabled)

    def submit_temporary(
        self, scene: str, payload: dict[str, Any], priority: int = 50, duration_seconds: int = 1800
    ) -> bool:
        with self._lock:
            self._check(scene)
            if duration_seconds <= 0:
                raise ValueError("Temporary content requires a positive duration")
            now = self.now()
            active = self._active(now)
            if active and active.priority > priority:
                return False
            temp = TemporaryOverride(
                scene=scene,
                payload=payload,
                priority=priority,
                created_at=now,
                expires_at=now + timedelta(seconds=duration_seconds),
            )
            self._save(temporary_override=temp.model_copy(deep=True))
            return True
