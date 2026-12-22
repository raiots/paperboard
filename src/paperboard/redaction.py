"""Recursive redaction helpers for non-sensitive configuration serialization."""

from typing import Any

REDACTED_VALUE = "[redacted]"


def redact_sensitive(value: Any) -> Any:
    """Redact secret-looking dictionary values while preserving structure."""
    if isinstance(value, dict):
        return {
            key: REDACTED_VALUE if _is_sensitive_key(key) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    if normalized.endswith(("_env", "_file", "_path")):
        return False
    if normalized == "key" or normalized.endswith("_key"):
        return True
    return any(word in normalized for word in ("token", "secret", "password"))
