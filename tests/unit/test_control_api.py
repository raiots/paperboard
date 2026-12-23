"""Exercise the public controls without a network, device or external services."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from fastapi.testclient import TestClient
from PIL import Image

from paperboard.app import create_app
from paperboard.config import AppConfig, DisplayConfig
from paperboard.contracts import DisplayMode, ProviderStatus
from paperboard.renderer.palette import compute_frame_hash, render_calibrated_preview
from paperboard.scenes import create_default_scene_registry

API = "/api/v1"


class Registry:
    refreshed = False

    async def refresh_all(self) -> None:
        self.refreshed = True

    def statuses(self) -> list[ProviderStatus]:
        return [ProviderStatus(name="clock", ok=True)]

    def collect_data(self, names: tuple[str, ...]) -> dict[str, Any]:
        assert "clock" in names
        return dict(clock=dict(time="07:00", date="2026-12-22"))


def config(path: Path) -> AppConfig:
    return AppConfig(
        display=DisplayConfig(preview_path=path / "panel.png"),
        providers={"vikunja": {"api_token": "secret-token"}},
    )


def test_manual_preview_and_providers(tmp_path: Path) -> None:
    registry = Registry()
    app = create_app(config(tmp_path), provider_registry=registry)
    with TestClient(app) as client:
        assert registry.refreshed
        assert client.get(API + "/providers").json()[0]["ok"]
        data = client.get(API + "/scenes").json()
        assert len(data["scenes"]) == 8
        assert data["effective_scene"] == "overview"
        assert not data["temporary_active"]
        result = client.post(API + "/scene", json=dict(scene="tasks", refresh=False)).json()
        assert result["pending_refresh"]
        assert client.get(API + "/status").json()["scene_state"] == "manual"
        assert client.get(API + "/status").json()["refresh_count"] == 1
        preview = client.get(API + "/preview")
        frame = (
            create_default_scene_registry()
            .get("tasks")
            .render(Registry().collect_data(("clock",)), (600, 400))
        )
        assert preview.headers["x-paperboard-frame-hash"] == compute_frame_hash(frame)
        assert client.post(API + "/refresh").json()["status"] == "rate_limited"
    with TestClient(create_app(config(tmp_path))) as client:
        assert client.get(API + "/scenes").json()["effective_scene"] == "tasks"
        providers = client.get(API + "/providers").json()
        assert len(providers) == 1
        assert providers[0]["name"] == "clock" and providers[0]["ok"] is True
        assert client.post(API + "/resume").json()["scene"] == "overview"


def test_priority_cooldown_and_expiry(tmp_path: Path) -> None:
    app = create_app(config(tmp_path))
    now = [datetime(2026, 12, 22, tzinfo=UTC)]
    control = app.state.control
    control.scheduler._now = lambda: now[0]
    clock = [0.0]
    control.pipeline._monotonic = lambda: clock[0]
    with TestClient(app) as client:
        client.post(API + "/scene", json=dict(scene="tasks", refresh=False))
        payload = dict(type="message", title="通知", message="Hello", duration=240, priority=60)
        result = client.post(API + "/display", json=payload).json()
        assert result["accepted"] and result["status"] == "rate_limited"
        assert result["pending_refresh"] and result["retry_after_seconds"] == 180
        assert result["estimated_display_at"] and result["expires_at"]
        assert (
            client.get(API + "/preview").headers["x-paperboard-frame-hash"] == result["frame_hash"]
        )
        rejected = client.post(API + "/display", json=dict(type="scene", scene="photo")).json()
        assert not rejected["accepted"]
        status = client.get(API + "/status").json()
        assert status["scene_state"] == "temporary" and status["active_scene"] == "message"
        clock[0] += 180
        control.next_attempt = 0
        control.tick()
        assert control.pipeline.snapshot().last_frame_hash == result["frame_hash"]
        now[0] += timedelta(seconds=240)
        clock[0] += 240
        control.tick()
        assert control.pipeline.snapshot().refresh_count == 3
        status = client.get(API + "/status").json()
        assert status["active_scene"] == "tasks" and not status["temporary_expires_at"]


def test_upload_and_reuse(tmp_path: Path) -> None:
    buf = BytesIO()
    Image.new("RGB", (30, 40), "red").save(buf, format="PNG")
    files = {"file": ("../../name.png", buf.getvalue(), "image/png")}
    with TestClient(create_app(config(tmp_path))) as client:
        response = client.post(
            API + "/upload", files=files, data=dict(display="true", fit="contain", caption="清水湾")
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["scene"] == "custom" and data["accepted"]
        assert data["filename"] == data["image_id"] + ".png"
        assert (tmp_path / "uploads" / data["filename"]).read_bytes() == buf.getvalue()
        raw = client.get(API + "/preview?raw=true")
        preview = client.get(API + "/preview")
        image = Image.open(BytesIO(raw.content))
        assert raw.headers["x-paperboard-frame-hash"] == data["frame_hash"]
        assert preview.headers["x-paperboard-frame-hash"] == compute_frame_hash(image)
        with Image.open(BytesIO(preview.content)) as measured:
            assert measured.copy() == render_calibrated_preview(image)
        assert image.getpixel((300, 200)) == (255, 0, 0)
        assert image.getpixel((0, 0)) == (255, 255, 255)
        assert client.post(API + "/upload", files={"file": ("invalid", b"bad")}).status_code == 422
        assert client.post(API + "/upload", files=files, data=dict(duration="0")).status_code == 422
        assert (
            client.post(
                API + "/upload", files={"file": ("big", b"x" * (10 * 1024**2 + 1))}
            ).status_code
            == 413
        )
        assert (
            client.post(API + "/display", json=dict(type="photo", image_id="bad")).status_code
            == 404
        )
        assert (
            client.post(API + "/display", json=dict(type="photo", image_path="/tmp")).status_code
            == 422
        )
    with TestClient(create_app(config(tmp_path))) as client:
        photo = client.post(
            API + "/display", json=dict(type="photo", image_id=data["image_id"])
        ).json()
        assert photo["scene"] == "photo"


def test_guarded_configuration(tmp_path: Path) -> None:
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    settings = config(tmp_path)
    settings.display.mode = DisplayMode.WAVESHARE
    with TestClient(create_app(settings, driver)) as client:
        for change in (
            dict(display={"min_refresh_interval_seconds": 179}),
            dict(timezone="unknown"),
            dict(display={"mode": "virtual"}),
            dict(providers={}),
            dict(schedule=[dict(start="10:00", end="10:00", scene="tasks")]),
        ):
            assert client.put(API + "/config", json=change).status_code == 422
        assert client.get(API + "/preview").status_code == 404
        driver.initialize.assert_not_called()
        assert client.post(API + "/refresh").json()["status"] == "displayed"
        rule = dict(name="hourly_break", scene="break", priority=20, minute_start=50, minute_end=60)
        change = dict(
            display={"min_refresh_interval_seconds": 210},
            timezone="UTC",
            schedule=[dict(start="09:00", end="20:00", **rule)],
        )
        result = client.put(API + "/config", json=change)
        assert result.status_code == 200 and "secret-token" not in result.text
        assert client.get(API + "/config").json() == result.json()
        assert result.json()["schedule"] == [dict(start="09:00:00", end="20:00:00", **rule)]
        assert (
            client.post(API + "/display", json={"type": "message"}).json()["retry_after_seconds"]
            > 200
        )
        driver.display.assert_called_once()
        assert client.post(API + "/scene", json=dict(scene="missing")).status_code == 422
        assert client.post(API + "/display", json=dict(type="scene")).status_code == 422


def test_override_expires_before_cooldown(tmp_path: Path) -> None:
    app = create_app(config(tmp_path), provider_registry=Registry())
    control = app.state.control
    now = [datetime(2026, 12, 22, tzinfo=UTC)]
    control.scheduler._now = lambda: now[0]
    with TestClient(app) as client:
        result = client.post(API + "/display", json=dict(type="message", duration=5)).json()
        assert result["accepted"] and result["estimated_display_at"] is None
        now[0] += timedelta(seconds=5)
        control.tick()
        assert control.pipeline.snapshot().refresh_count == 1
        assert client.get(API + "/status").json()["scene_state"] == "automatic"


def test_physical_failure_is_sanitized(tmp_path: Path) -> None:
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    driver.display.side_effect = RuntimeError("private transport details")
    with TestClient(create_app(config(tmp_path), driver)) as client:
        result = client.post(API + "/refresh")
        assert result.json()["error"] == "display_failed"
        assert "private" not in client.get(API + "/status").text
        assert client.post(API + "/refresh").json()["status"] == "rate_limited"
        driver.display.assert_called_once()
