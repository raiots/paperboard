"""Dashboard controls use cached data and leave display submission to the scheduler."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from PIL import Image

from paperboard.app import create_app
from paperboard.config import AppConfig
from paperboard.contracts import DisplayMode
from paperboard.renderer.palette import (
    SPECTRA_6_COLORS,
    SPECTRA_6_MEASURED_COLORS,
    compute_frame_hash,
    render_calibrated_preview,
)
from paperboard.storage import StateStore

SCENES = "/api/v1/scenes"


def test_rotation_queues_refresh_and_survives_scene_updates_and_restart(tmp_path: Path) -> None:
    db = tmp_path / "state.db"
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    app = create_app(AppConfig(), driver, state_path=db)
    client = TestClient(app)
    control = app.state.control
    control.start()  # Drive the scheduler explicitly without racing its background loop.
    assert client.get("/api/v1/status").json()["rotation"] == 0
    for invalid in (45, 90):
        response = client.put("/api/v1/config", json={"display": {"rotation": invalid}})
        assert response.status_code == 422
    client.post("/api/v1/scene", json={"scene": "tasks", "refresh": False})
    response = client.put("/api/v1/config", json={"display": {"rotation": 180}})
    assert response.status_code == 200
    assert response.json()["display"]["rotation"] == 180
    status = client.get("/api/v1/status").json()
    assert status["rotation"] == 180 and status["pending_refresh"]
    assert status["next_attempt_seconds"] == 0
    driver.set_rotation.assert_called_once_with(180)
    driver.display.assert_not_called()
    control.tick()
    driver.display.assert_called_once()
    assert not client.get("/api/v1/status").json()["pending_refresh"]
    client.post(f"{SCENES}/photo/enabled", json={"enabled": False})

    restored = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    client = TestClient(create_app(AppConfig(), restored, state_path=db))
    assert client.get("/api/v1/config").json()["display"]["rotation"] == 180
    restored.set_rotation.assert_called_once_with(180)
    restored.display.assert_not_called()
    status = client.get("/api/v1/status").json()
    assert status["rotation"] == 180 and status["active_scene"] == "tasks"
    assert StateStore(db).load_state().disabled_scenes == ("photo",)


def test_saved_zero_rotation_overrides_config_on_restart(tmp_path: Path) -> None:
    db = tmp_path / "state.db"
    config = AppConfig()
    config.display.rotation = 180
    client = TestClient(create_app(config.model_copy(deep=True), state_path=db))
    assert client.get("/api/v1/status").json()["rotation"] == 180
    assert client.put("/api/v1/config", json={"display": {"rotation": 0}}).status_code == 200
    restarted = TestClient(create_app(config, state_path=db))
    assert restarted.get("/api/v1/config").json()["display"]["rotation"] == 0


def test_scene_previews_use_cache_without_waking_display(tmp_path: Path) -> None:
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    cache = Mock()
    cache.collect_data.return_value = {"clock": {"time": "18:45"}}
    app = create_app(AppConfig(), driver, cache, tmp_path / "state.db")
    client = TestClient(app)
    for scene in client.get(SCENES).json()["scenes"]:
        url = f"{SCENES}/{scene['name']}/preview"
        response = client.get(url)
        raw = client.get(url + "?raw=true")
        assert raw.status_code == 200
        assert raw.headers["cache-control"] == "no-store"
        assert raw.headers["content-type"] == "image/png"
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-type"] == "image/png"
        cache.collect_data.assert_called_with(tuple(scene["required_providers"]))
        with (
            Image.open(BytesIO(raw.content)) as frame,
            Image.open(BytesIO(response.content)) as preview,
        ):
            assert raw.headers["x-paperboard-frame-hash"] == compute_frame_hash(frame)
            assert response.headers["x-paperboard-frame-hash"] == compute_frame_hash(frame)
            assert preview.copy() == render_calibrated_preview(frame)
            inks = preview.getcolors(6)
            assert inks and {color for _, color in inks} <= set(SPECTRA_6_MEASURED_COLORS)
            assert frame.size == (600, 400)
            colors = frame.getcolors(6)
            assert colors and {color for _, color in colors} <= set(SPECTRA_6_COLORS)
    assert client.get(f"{SCENES}/unknown/preview").status_code == 404
    cache.refresh_all.assert_not_called()
    assert not driver.method_calls
    assert not app.state.pipeline.snapshot().preview_available


def test_toggle_persists_and_keeps_one_scene_enabled(tmp_path: Path) -> None:
    db = tmp_path / "state.db"
    client = TestClient(create_app(AppConfig(), state_path=db))
    disable = {"enabled": False}
    assert client.post(f"{SCENES}/bad/enabled", json=disable).status_code == 404
    assert client.post(f"{SCENES}/tasks/enabled", json={"enabled": "no"}).status_code == 422
    names = [item["name"] for item in client.get(SCENES).json()["scenes"]]
    for name in names[:-1]:
        response = client.post(f"{SCENES}/{name}/enabled", json=disable)
        assert response.json() == client.get(SCENES).json()
        assert response.json()["effective_scene"] != name
    client = TestClient(create_app(AppConfig(), state_path=db))
    assert client.post(f"{SCENES}/{names[-1]}/enabled", json=disable).status_code == 422
    assert client.get(SCENES).json()["effective_scene"] == names[-1]
    assert client.get(f"{SCENES}/overview/preview").status_code == 200
    result = client.post(f"{SCENES}/overview/enabled", json={"enabled": True})
    assert result.json()["effective_scene"] == "overview"


def test_history_filters_missing_files_before_limiting(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    client = TestClient(create_app(AppConfig(), state_path=store.path))
    assert client.get("/api/v1/uploads").json() == {"uploads": []}
    for index in range(23):
        path = tmp_path / f"{index}.png"
        path.touch()
        store.record_upload(str(index), path.name, path)
    (tmp_path / "21.png").unlink()
    uploads = client.get("/api/v1/uploads").json()["uploads"]
    assert len(uploads) == 20
    assert uploads[:2] == store.list_uploads(limit=2)
    assert [entry["image_id"] for entry in uploads[:2]] == ["22", "20"]
    assert set(uploads[0]) == {"image_id", "filename", "created_at"}
    assert uploads[0]["filename"] == "22.png"
