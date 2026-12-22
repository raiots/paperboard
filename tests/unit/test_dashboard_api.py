"""Dashboard controls use cached data and leave display submission to the scheduler."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from PIL import Image

from paperboard.app import create_app
from paperboard.config import AppConfig
from paperboard.contracts import DisplayMode
from paperboard.renderer.palette import SPECTRA_6_COLORS
from paperboard.storage import StateStore

SCENES = "/api/v1/scenes"


def test_scene_previews_use_cache_without_waking_display(tmp_path: Path) -> None:
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    cache = Mock()
    cache.collect_data.return_value = {"clock": {"time": "18:45"}}
    app = create_app(AppConfig(), driver, cache, tmp_path / "state.db")
    client = TestClient(app)
    for scene in client.get(SCENES).json()["scenes"]:
        response = client.get(f"{SCENES}/{scene['name']}/preview")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-type"] == "image/png"
        cache.collect_data.assert_called_with(tuple(scene["required_providers"]))
        with Image.open(BytesIO(response.content)) as frame:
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
