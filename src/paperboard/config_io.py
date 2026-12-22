"""YAML and environment loading internals for PaperBoard configuration."""

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

from paperboard.contracts import DisplayMode

ENV_PREFIX = "PAPERBOARD_"


class _EnvironmentOverrides(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, env_file=".env", extra="ignore")

    config: str | None = None
    display_mode: DisplayMode | None = None
    host: str | None = None
    port: int | None = None


def read_yaml_config(path: Path) -> dict[str, Any]:
    """Read a YAML file as a root mapping, treating a missing/empty file as empty."""
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML configuration: {path}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"configuration root must be a mapping: {path}")
    return data


def read_environment_overrides() -> _EnvironmentOverrides:
    """Read simple environment overrides, including supported dotenv values."""
    return _EnvironmentOverrides()


def apply_environment_overrides(
    raw: dict[str, Any], overrides: _EnvironmentOverrides | None = None
) -> None:
    """Apply documented simple variables and generic double-underscore variables."""
    overrides = overrides or read_environment_overrides()
    _apply_nested_env_overrides(raw)
    _apply_simple_env_overrides(raw, overrides)


def _apply_simple_env_overrides(raw: dict[str, Any], overrides: _EnvironmentOverrides) -> None:
    if overrides.display_mode is not None:
        _set_nested(raw, ("display", "mode"), overrides.display_mode.value)
    if overrides.host is not None:
        _set_nested(raw, ("server", "host"), overrides.host)
    if overrides.port is not None:
        _set_nested(raw, ("server", "port"), overrides.port)


def _apply_nested_env_overrides(raw: dict[str, Any]) -> None:
    simple_names = {f"{ENV_PREFIX}DISPLAY_MODE", f"{ENV_PREFIX}HOST", f"{ENV_PREFIX}PORT"}
    for key, value in os.environ.items():
        if not key.startswith(ENV_PREFIX) or key == f"{ENV_PREFIX}CONFIG" or key in simple_names:
            continue
        suffix = key.removeprefix(ENV_PREFIX).lower()
        if "__" not in suffix:
            continue
        path = tuple(part for part in suffix.split("__") if part)
        if path:
            _set_nested(raw, path, _parse_env_value(value))


def _parse_env_value(value: str) -> Any:
    try:
        return yaml.safe_load(value)
    except yaml.YAMLError:
        return value


def _set_nested(raw: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    current = raw
    for part in path[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[path[-1]] = value
