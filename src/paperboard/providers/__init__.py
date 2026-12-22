"""Public provider API and configuration-driven registration."""

from math import isfinite

from paperboard.config import AppConfig
from paperboard.providers.beszel import BeszelProvider
from paperboard.providers.cache import CachedProviderSnapshot, ProviderRegistry
from paperboard.providers.clock import ClockProvider
from paperboard.providers.vikunja import VikunjaProvider
from paperboard.providers.weather import WeatherProvider

__all__ = [
    "BeszelProvider",
    "CachedProviderSnapshot",
    "ClockProvider",
    "ProviderRegistry",
    "VikunjaProvider",
    "WeatherProvider",
    "build_provider_registry",
]

# Only non-secret provider settings can be passed through from configuration.
_BUILTINS = (
    (ClockProvider, 30, ("timezone",)),
    (WeatherProvider, 1800, ("latitude", "longitude", "location", "timezone", "timeout_seconds")),
    (VikunjaProvider, 300, ("base_url", "token_env", "max_tasks", "timeout_seconds")),
    (
        BeszelProvider,
        60,
        (
            "base_url",
            "token_env",
            "identity_env",
            "password_env",
            "auth_collection",
            "timeout_seconds",
        ),
    ),
)


def build_provider_registry(config: AppConfig) -> ProviderRegistry:
    """Build enabled providers without contacting services or reading credentials."""
    registry = ProviderRegistry()
    for provider, default_interval, keys in _BUILTINS:
        settings = config.providers.get(provider.name, {})
        if settings.get("enabled", provider is ClockProvider) is not True:
            continue
        options = {key: settings[key] for key in keys if settings.get(key) not in (None, "")}
        if "timezone" in keys:
            options.setdefault("timezone", config.timezone)
        if "timeout_seconds" in options:
            timeout = float(options["timeout_seconds"])
            if not isfinite(timeout) or timeout <= 0:
                raise ValueError("Provider timeout must be positive and finite")
            options["timeout_seconds"] = timeout
        interval = settings.get(
            "interval_seconds", settings.get("refresh_interval_seconds", default_interval)
        )
        registry.register(provider(**options), interval_seconds=int(interval))
    return registry
