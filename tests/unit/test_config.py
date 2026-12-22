"""Configuration model, loading, override, and redaction tests."""

import os
from datetime import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from paperboard.config import AppConfig, DisplayConfig, load_config

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_paperboard_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith("PAPERBOARD_"):
            monkeypatch.delenv(key, raising=False)


def test_default_config_is_safe_virtual_display() -> None:
    config = AppConfig()

    assert config.server.host == "127.0.0.1"
    assert config.server.port == 8000
    assert config.display.mode == "virtual"
    assert config.display.width == 600
    assert config.display.height == 400
    assert config.display.min_refresh_interval_seconds == 180
    assert config.display.default_refresh_interval_seconds == 900
    assert config.display.hardware.spi_bus == 3
    assert config.display.hardware.rst_chip == "gpiochip3"


def test_yaml_loading_and_schedule_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
server:
  host: 0.0.0.0
  port: 8123
display:
  width: 600
  height: 400
schedule:
  - scene: overview
    start: "07:00"
    end: "18:30"
    priority: 10
providers:
  weather:
    enabled: false
""".strip(),
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.server.host == "0.0.0.0"
    assert config.server.port == 8123
    assert config.schedule[0].name is None
    assert config.schedule[0].scene == "overview"
    assert config.schedule[0].start == time(7, 0)
    assert config.schedule[0].end == time(18, 30)
    assert config.providers["weather"]["enabled"] is False


def test_config_example_is_valid_and_matches_rock3c_defaults() -> None:
    config = load_config(PROJECT_ROOT / "config.example.yaml")

    assert config.display.hardware.spi_bus == 3
    assert config.display.hardware.spi_device == 0
    assert config.display.hardware.rst_line == 1
    assert config.display.hardware.power_line == 3
    assert config.display.hardware.busy_line == 10
    assert config.display.hardware.dc_line == 17
    assert config.display.default_refresh_interval_seconds == 600
    assert [(entry.name, entry.priority) for entry in config.schedule] == [
        ("hourly_break", 20),
        ("work_overview", 10),
        ("off_hours_rest", 5),
    ]


def test_simple_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPERBOARD_DISPLAY_MODE", "virtual")
    monkeypatch.setenv("PAPERBOARD_HOST", "0.0.0.0")
    monkeypatch.setenv("PAPERBOARD_PORT", "8123")

    config = load_config()

    assert config.display.mode == "virtual"
    assert config.server.host == "0.0.0.0"
    assert config.server.port == 8123


def test_dotenv_can_select_config_file_and_override_scalar_values(tmp_path: Path) -> None:
    (tmp_path / "custom.yaml").write_text("server:\n  host: 192.0.2.20\n", encoding="utf-8")
    (tmp_path / ".env").write_text(
        "PAPERBOARD_CONFIG=custom.yaml\n"
        "PAPERBOARD_PORT=8125\n"
        "PAPERBOARD_DISPLAY__MIN_REFRESH_INTERVAL_SECONDS=45\n",
        encoding="utf-8",
    )

    config = load_config()

    assert config.server.host == "192.0.2.20"
    assert config.server.port == 8125
    assert config.display.min_refresh_interval_seconds == 45


def test_process_env_beats_dotenv_even_across_nested_and_simple_forms(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "PAPERBOARD_DISPLAY_MODE=virtual\nPAPERBOARD_HOST=192.0.2.99\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PAPERBOARD_DISPLAY__MODE", "waveshare")
    monkeypatch.setenv("PAPERBOARD_SERVER__HOST", "127.0.0.1")

    config = load_config()

    assert config.display.mode == "waveshare"
    assert config.server.host == "127.0.0.1"


def test_nested_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPERBOARD_DISPLAY__MIN_REFRESH_INTERVAL_SECONDS", "30")
    monkeypatch.setenv("PAPERBOARD_SERVER__HOST", "192.0.2.10")

    config = load_config()

    assert config.display.min_refresh_interval_seconds == 30
    assert config.server.host == "192.0.2.10"


def test_waveshare_refresh_interval_has_strict_hardware_guard() -> None:
    with pytest.raises(ValidationError, match="min_refresh_interval_seconds >= 180"):
        DisplayConfig(mode="waveshare", min_refresh_interval_seconds=179)


def test_virtual_mode_allows_explicit_short_interval_for_testing() -> None:
    config = DisplayConfig(mode="virtual", min_refresh_interval_seconds=5)

    assert config.min_refresh_interval_seconds == 5


def test_public_config_recursively_redacts_sensitive_values() -> None:
    config = AppConfig(
        providers={
            "vikunja": {
                "enabled": True,
                "base_url": "https://alice:topsecret@vikunja.local:8443/api/v1?token=leak#frag",
                "api_token": "secret-token",
                "apiKey": "camel-secret",
                "authorization": "Bearer xyz",
                "custom_unlisted_field": "hidden-by-default",
                "token_env": "VIKUNJA_API_TOKEN",
                "nested": {"password": "secret-password", "access_key": "secret-key"},
            }
        }
    )

    public = config.to_public_dict()
    provider = public["providers"]["vikunja"]

    assert provider["enabled"] is True
    assert provider["base_url"] == "https://redacted@vikunja.local:8443/api/v1"
    assert provider["api_token"] == "[redacted]"
    assert provider["apiKey"] == "[redacted]"
    assert provider["authorization"] == "[redacted]"
    assert provider["custom_unlisted_field"] == "[redacted]"
    assert provider["token_env"] == "VIKUNJA_API_TOKEN"
    assert provider["nested"]["password"] == "[redacted]"
    assert provider["nested"]["access_key"] == "[redacted]"


def test_empty_process_env_overrides_dotenv_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from paperboard.config_io import read_secret_env

    (tmp_path / ".env").write_text("VIKUNJA_API_TOKEN=from-dotenv\n", encoding="utf-8")
    assert read_secret_env("VIKUNJA_API_TOKEN") == "from-dotenv"
    monkeypatch.setenv("VIKUNJA_API_TOKEN", "")
    assert read_secret_env("VIKUNJA_API_TOKEN") is None
