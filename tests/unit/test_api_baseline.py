"""Baseline FastAPI endpoint tests."""

from fastapi.testclient import TestClient

from paperboard import __version__
from paperboard.app import create_app
from paperboard.config import AppConfig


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
    assert payload["active_scene"] is None
    assert payload["scene_state"] == "idle"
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
    response = make_client().get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>PaperBoard</title>" in response.text
    assert '<script type="module" src="./scripts/main.js"></script>' in response.text
    assert "./styles/tokens.css" in response.text
    assert "./styles/base.css" in response.text
