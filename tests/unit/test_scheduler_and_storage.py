"""Deterministic wall-clock, persistence and arbitration checks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from paperboard.config import AppConfig, ScheduleEntry
from paperboard.config_io import read_yaml_config
from paperboard.scenes import create_default_scene_registry
from paperboard.scheduler import SceneScheduler
from paperboard.storage import StateStore


def make_scheduler(path: Path, now: list[datetime]) -> SceneScheduler:
    config = AppConfig.model_validate(
        dict(
            timezone="Asia/Hong_Kong",
            schedule=[
                dict(start="23:00", end="07:00", scene="photo"),
                dict(start="06:30", end="09:00", scene="tasks", priority=1),
            ],
        )
    )
    return SceneScheduler(config, create_default_scene_registry(), StateStore(path), lambda: now[0])


def test_schedule(tmp_path: Path) -> None:
    now = [datetime(2026, 1, 1, 15, tzinfo=UTC)]
    path = tmp_path / "new/state.db"
    scheduler = make_scheduler(path, now)
    assert scheduler.current().scene == "photo"
    now[0] += timedelta(hours=7, minutes=30)
    assert scheduler.current().scene == "tasks"
    scheduler.set_enabled("tasks", False)
    scheduler = make_scheduler(path, now)
    assert scheduler.current().scene == "photo"
    now[0] += timedelta(minutes=30)
    assert scheduler.current().scene == "overview"
    with pytest.raises(ValueError):
        scheduler.set_manual("tasks")
    scheduler.set_enabled("tasks", True)
    assert scheduler.current().scene == "tasks"
    now[0] += timedelta(hours=2)
    assert scheduler.current().scene == "overview"


def test_hourly_schedule(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[2] / "config.example.yaml"
    config = AppConfig.model_validate(read_yaml_config(example))
    # Put the lower-priority overview ahead of the break to exercise priority resolution.
    config.schedule.reverse()
    now = datetime(2026, 1, 1, 8, 59)
    scheduler = SceneScheduler(
        config, create_default_scene_registry(), StateStore(tmp_path / "state.db"), lambda: now
    )
    for hour, minute, scene in [
        (8, 59, "rest"),
        (9, 0, "overview"),
        (9, 49, "overview"),
        (9, 50, "break"),
        (9, 59, "break"),
        (10, 0, "overview"),
        (19, 50, "break"),
        (20, 0, "rest"),
        (20, 50, "rest"),
    ]:
        now = now.replace(hour=hour, minute=minute)
        assert scheduler.current().scene == scene


def test_overnight_minute_window(tmp_path: Path) -> None:
    config = AppConfig.model_validate(
        dict(
            schedule=[dict(scene="rest", start="23:05", end="01:15", minute_start=0, minute_end=10)]
        )
    )
    now = datetime(2026, 1, 1, 23, 4)
    scheduler = SceneScheduler(
        config, create_default_scene_registry(), StateStore(tmp_path / "state.db"), lambda: now
    )
    assert scheduler.current().scene == "overview"
    now += timedelta(minutes=1)
    assert scheduler.current().scene == "rest"
    now += timedelta(minutes=5)
    assert scheduler.current().scene == "overview"
    now += timedelta(minutes=50)
    assert scheduler.current().scene == "rest"


@pytest.mark.parametrize(
    ("start", "end"), [(50, None), (None, 60), (50, 50), (55, 50), (-1, 10), (50, 61)]
)
def test_invalid_minute_window(start: int | None, end: int | None) -> None:
    with pytest.raises(ValidationError, match="minute_"):
        ScheduleEntry.model_validate(
            dict(scene="break", start="09:00", end="20:00", minute_start=start, minute_end=end)
        )


def test_preemption_and_restart(tmp_path: Path) -> None:
    now = [datetime(2026, 1, 1, 15, tzinfo=UTC)]
    path = tmp_path / "store.db"
    scheduler = make_scheduler(path, now)
    scheduler.set_manual("infrastructure")
    assert scheduler.submit_temporary("message", {}, 20, 10)
    assert scheduler.submit_temporary("custom", {}, 25, 10)
    assert not scheduler.submit_temporary("photo", {}, 24, 20)
    assert scheduler.current().scene == "custom"
    assert scheduler.submit_temporary("message", {"title": "test"}, 25, 5)
    scheduler = make_scheduler(path, now)
    temp = scheduler.current().temporary
    assert temp and temp.payload == {"title": "test"}
    now[0] += timedelta(seconds=5)
    assert scheduler.current().scene == "infrastructure"
    assert scheduler.submit_temporary("message", {}, duration_seconds=2)
    now[0] += timedelta(seconds=2)
    scheduler = make_scheduler(path, now)
    assert scheduler.store.load_state().temporary_override is None
    assert scheduler.current().scene == "infrastructure"
    scheduler.submit_temporary("message", {})
    scheduler.resume_automatic()
    assert make_scheduler(path, now).current().scene == "photo"
    with pytest.raises(ValueError):
        scheduler.submit_temporary("message", {}, duration_seconds=0)


def test_upload_index(tmp_path: Path) -> None:
    path = tmp_path / "store.db"
    store = StateStore(path)
    with ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                lambda i: store.record_upload(str(i), "test.png", tmp_path / f"{i}.png"), range(10)
            )
        )
    fresh = StateStore(path)
    assert fresh.upload_path("7") == tmp_path / "7.png"
    assert fresh.upload_path("missing") is None
