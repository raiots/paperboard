"""Baseline FastAPI endpoint tests."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from paperboard import __version__
from paperboard.app import create_app
from paperboard.config import AppConfig, DisplayConfig
from paperboard.contracts import DisplayMode
from paperboard.renderer.palette import (
    SPECTRA_6_COLORS,
    SPECTRA_6_MEASURED_COLORS,
    compute_frame_hash,
    render_calibrated_preview,
)


@pytest.fixture(autouse=True)
def isolate_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def make_client(config: AppConfig | None = None) -> TestClient:
    return TestClient(create_app(config or AppConfig()))


def test_health_reports_ok_and_version() -> None:
    response = make_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_status_reports_runtime_and_display_baseline() -> None:
    response = make_client().get("/api/v1/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "virtual"
    assert payload["resolution"] == {"width": 600, "height": 400}
    assert payload["min_refresh_interval_seconds"] == 180
    assert payload["default_refresh_interval_seconds"] == 900
    assert payload["active_scene"] == "overview"
    assert payload["scene_state"] == "automatic"
    assert payload["uptime_seconds"] >= 0


def test_public_config_is_present_and_does_not_leak_secret_values() -> None:
    config = AppConfig(providers={"vikunja": {"api_token": "secret-token"}})
    response = make_client(config).get("/api/v1/config")

    assert response.status_code == 200
    payload = response.json()
    assert payload["display"]["hardware"]["spi_bus"] == 3
    assert payload["providers"]["vikunja"]["api_token"] == "[redacted]"
    assert "secret-token" not in response.text


def test_root_serves_vanilla_dashboard() -> None:
    client = make_client()
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert "<title>PaperBoard</title>" in response.text
    assert '<script type="module" src="./scripts/main.js"></script>' in response.text
    assert "./styles/tokens.css" in response.text
    assert "./styles/base.css" in response.text

    web_root = Path(__file__).resolve().parents[2] / "web"
    for asset in sorted(web_root.rglob("*")):
        if not asset.is_file() or asset.suffix not in {".html", ".js", ".css"}:
            continue
        url = "/" + asset.relative_to(web_root).as_posix()
        asset_response = client.get(url)
        assert asset_response.status_code == 200, url
        assert asset_response.headers["cache-control"] == "no-cache", url


def test_startup_preview_matches_disk_status_and_spectra_inks(tmp_path: Path) -> None:
    path = tmp_path / "frame.png"
    config = AppConfig(display=DisplayConfig(preview_path=path))
    with make_client(config) as client:
        status = client.get("/api/v1/status").json()
        assert status["preview_available"] is True
        assert status["refresh_count"] == 1
        assert status["last_refresh_at"]
        assert status["last_error"] is None
        measured = client.get("/api/v1/preview")
        assert measured.status_code == 200
        assert measured.headers["cache-control"] == "no-store"
        assert measured.headers["content-type"] == "image/png"
        assert measured.headers["x-paperboard-frame-hash"] == status["last_frame_hash"]
        response = client.get("/api/v1/preview?raw=true")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.headers["cache-control"] == "no-store"
        assert response.content == path.read_bytes()
        with Image.open(BytesIO(response.content)) as png:
            assert png.format == "PNG"
            assert png.mode == "RGB"
            assert png.size == (600, 400)
            colors = png.getcolors(maxcolors=6)
            assert colors is not None
            assert {color for _, color in colors} == set(SPECTRA_6_COLORS)
            assert compute_frame_hash(png) == status["last_frame_hash"]
            assert response.headers["x-paperboard-frame-hash"] == compute_frame_hash(png)
            with Image.open(BytesIO(measured.content)) as preview:
                colors = preview.getcolors(6)
                assert colors and {color for _, color in colors} == set(SPECTRA_6_MEASURED_COLORS)
                assert preview.copy() == render_calibrated_preview(png)


def test_preview_without_lifespan_initializes_virtual_only(tmp_path: Path) -> None:
    config = AppConfig(display=DisplayConfig(preview_path=tmp_path / "frame.png"))
    client = make_client(config)
    assert client.get("/api/v1/preview").status_code == 200
    assert client.post("/api/v1/refresh").json()["status"] == "skipped_duplicate"


def test_refresh_is_explicit_for_physical_drivers_and_deduplicates() -> None:
    driver = Mock(mode=DisplayMode.WAVESHARE, size=(600, 400))
    with TestClient(create_app(AppConfig(), driver)) as client:
        assert client.get("/api/v1/preview").status_code == 404
        driver.initialize.assert_not_called()
        driver.display.assert_not_called()
        first = client.post("/api/v1/refresh")
        assert first.status_code == 200
        status = client.get("/api/v1/status").json()
        assert status["mode"] == "waveshare"
        assert status["refresh_count"] == 1
        assert first.json() == {
            "status": "displayed",
            "frame_hash": status["last_frame_hash"],
            "retry_after_seconds": None,
            "error": None,
        }
        assert client.post("/api/v1/refresh").json() == {
            **first.json(),
            "status": "skipped_duplicate",
        }
        driver.display.assert_called_once()
        driver.sleep.assert_called_once()
    driver.close.assert_called_once()


def test_failed_driver_keeps_api_online() -> None:
    driver = Mock(mode=DisplayMode.VIRTUAL, size=(600, 400))
    driver.display.side_effect = RuntimeError("write failed")
    with TestClient(create_app(AppConfig(), driver)) as client:
        assert client.get("/api/v1/preview").status_code == 404
        assert client.get("/api/v1/status").json()["last_error"] == "write failed"
        assert client.post("/api/v1/refresh").json()["status"] == "error"
        assert client.get("/health").status_code == 200


def test_waveshare_config_builds_hardware_driver_lazily() -> None:
    config = AppConfig(display=DisplayConfig(mode=DisplayMode.WAVESHARE))
    with TestClient(create_app(config)) as client:
        status = client.get("/api/v1/status").json()
        assert status["mode"] == "waveshare"
        assert status["preview_available"] is False
        assert client.get("/api/v1/preview").status_code == 404
