"""YAML and source-ordered environment loading for PaperBoard configuration."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

ENV_PREFIX = "PAPERBOARD_"
_SIMPLE_PATHS: dict[str, tuple[str, ...]] = {
    f"{ENV_PREFIX}DISPLAY_MODE": ("display", "mode"),
    f"{ENV_PREFIX}HOST": ("server", "host"),
    f"{ENV_PREFIX}PORT": ("server", "port"),
}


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


def read_dotenv_values(path: Path = Path(".env")) -> dict[str, str]:
    """Parse key=value pairs from a local .env file if present."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        if not key:
            continue
        values[key] = _strip_quotes(raw_value.strip())
    return values


def read_secret_env(name: str, dotenv_path: Path = Path(".env")) -> str | None:
    """Read an environment variable with process os.environ taking precedence over .env."""
    if name in os.environ:
        value = os.environ[name]
        return value if value != "" else None
    fallback = read_dotenv_values(dotenv_path).get(name)
    return fallback if fallback else None


def resolve_config_path(
    explicit_path: str | Path | None,
    dotenv_values: Mapping[str, str],
    env: Mapping[str, str] | None = None,
) -> Path:
    """Resolve config path with explicit arg > process env > .env > default."""
    process_env = os.environ if env is None else env
    selected = (
        explicit_path
        or process_env.get(f"{ENV_PREFIX}CONFIG")
        or dotenv_values.get(f"{ENV_PREFIX}CONFIG")
        or "config.yaml"
    )
    return Path(selected)


def apply_environment_overrides(
    raw: dict[str, Any],
    dotenv_values: Mapping[str, str] | None = None,
    env: Mapping[str, str] | None = None,
) -> None:
    """Apply overrides in strict source order: .env first, then process os.environ."""
    dotenv = read_dotenv_values() if dotenv_values is None else dotenv_values
    process_env = os.environ if env is None else env
    _apply_env_source(raw, dotenv)
    _apply_env_source(raw, process_env)


def _apply_env_source(raw: dict[str, Any], source: Mapping[str, str]) -> None:
    for key, value in source.items():
        if not key.startswith(ENV_PREFIX) or key == f"{ENV_PREFIX}CONFIG":
            continue
        if key in _SIMPLE_PATHS:
            continue
        suffix = key.removeprefix(ENV_PREFIX).lower()
        if "__" not in suffix:
            continue
        path = tuple(part for part in suffix.split("__") if part)
        if path:
            _set_nested(raw, path, _parse_env_value(value))

    for key, path in _SIMPLE_PATHS.items():
        if key in source and source[key] != "":
            _set_nested(raw, path, _parse_env_value(source[key]))


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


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
