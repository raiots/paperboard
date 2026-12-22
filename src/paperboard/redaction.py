"""Safe public-config serialization and recursive secret redaction."""

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

REDACTED_VALUE = "[redacted]"
PUBLIC_PROVIDER_KEYS = frozenset(
    {
        "enabled",
        "location",
        "latitude",
        "longitude",
        "units",
        "base_url",
        "token_env",
        "identity_env",
        "password_env",
        "auth_collection",
        "max_tasks",
        "interval_seconds",
        "refresh_interval_seconds",
        "timeout_seconds",
    }
)
SENSITIVE_WORDS = (
    "token",
    "secret",
    "password",
    "passwd",
    "pwd",
    "auth",
    "credential",
    "cookie",
    "session",
    "bearer",
    "private",
    "apikey",
)
_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")


def redact_public_config(config_data: dict[str, Any]) -> dict[str, Any]:
    """Serialize config for public API output, allowlisting provider fields."""
    result: dict[str, Any] = {}
    for key, value in config_data.items():
        if key == "providers" and isinstance(value, dict):
            result[key] = {name: _redact_provider_entry(entry) for name, entry in value.items()}
        elif _is_sensitive_key(key):
            result[key] = REDACTED_VALUE
        else:
            result[key] = redact_sensitive(value)
    return result


def redact_sensitive(value: Any) -> Any:
    """Recursively redact sensitive keys and credential-bearing URLs."""
    if isinstance(value, dict):
        return {
            key: REDACTED_VALUE if _is_sensitive_key(key) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str):
        return _sanitize_url_credentials(value)
    return value


def _redact_provider_entry(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return REDACTED_VALUE
    sanitized: dict[str, Any] = {}
    for key, value in entry.items():
        if key in PUBLIC_PROVIDER_KEYS:
            sanitized[key] = redact_sensitive(value)
        elif isinstance(value, dict):
            sanitized[key] = _redact_all_leaves(value)
        else:
            sanitized[key] = REDACTED_VALUE
    return sanitized


def _redact_all_leaves(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _redact_all_leaves(v) for k, v in value.items()}
    if isinstance(value, list):
        return [REDACTED_VALUE for _ in value]
    return REDACTED_VALUE


def _is_sensitive_key(key: str) -> bool:
    normalized = _CAMEL_BOUNDARY.sub("_", key).lower().replace("-", "_")
    if normalized.endswith(("_env", "_file", "_path")):
        return False
    if normalized == "key" or normalized.endswith("_key"):
        return True
    return any(word in normalized for word in SENSITIVE_WORDS)


def _sanitize_url_credentials(value: str) -> str:
    if "://" not in value:
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return REDACTED_VALUE
    if not parts.scheme or not parts.netloc:
        return value
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    netloc = f"redacted@{host}" if (parts.username or parts.password) else host
    if parts.port is not None:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
