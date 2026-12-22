"""Provider health and in-memory snapshots, independent of the display pipeline."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict

from paperboard.contracts import DataProvider, ProviderStatus


class NotConfiguredError(RuntimeError):
    """An enabled provider is missing its endpoint or credentials."""


def _initial(name: str) -> ProviderStatus:
    return ProviderStatus(name=name, ok=False, message="Not fetched")


def _status(name: str, error: Exception | None = None) -> ProviderStatus:
    # Exceptions can contain credentials, URLs, and response bodies.
    message = ""
    if isinstance(error, NotConfiguredError):
        message = "Not configured"
    elif isinstance(error, (httpx.TimeoutException, TimeoutError)):
        message = "Request timed out"
    elif isinstance(error, httpx.HTTPStatusError):
        message = f"HTTP {error.response.status_code}"
    elif error is not None:
        message = "Fetch failed"
    return ProviderStatus(
        name=name, ok=error is None, message=message, updated_at=datetime.now(UTC)
    )


class TrackedProvider(ABC):
    """Record health even when a built-in provider is used without a registry."""

    name: str

    def __init__(self) -> None:
        self._health = _initial(self.name)

    @abstractmethod
    async def _fetch(self) -> dict[str, Any]: ...

    async def fetch(self) -> dict[str, Any]:
        try:
            payload = await self._fetch()
        except Exception as error:
            self._health = _status(self.name, error)
            raise
        self._health = _status(self.name)
        return payload

    async def health(self) -> ProviderStatus:
        return self._health


class CachedProviderSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    data: dict[str, Any] | None
    status: ProviderStatus
    stale: bool
    fetched_at: datetime | None


@dataclass
class _Entry:
    provider: DataProvider
    interval_seconds: int
    snapshot: CachedProviderSnapshot
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    next_attempt: float | None = None


class ProviderRegistry:
    """Serialize each provider's refreshes while allowing unrelated fetches to overlap."""

    def __init__(self, refresh_timeout_seconds: float = 15.0) -> None:
        self._entries: dict[str, _Entry] = {}
        self._refresh_timeout = refresh_timeout_seconds

    def register(self, provider: DataProvider, interval_seconds: int = 300) -> None:
        name = provider.name
        if name in self._entries:
            raise ValueError(f"Duplicate provider: {name}")
        if interval_seconds < 0:
            raise ValueError("Provider interval must be nonnegative")
        snapshot = CachedProviderSnapshot(
            name=name, data=None, status=_initial(name), stale=True, fetched_at=None
        )
        self._entries[name] = _Entry(provider, interval_seconds, snapshot)

    def names(self) -> tuple[str, ...]:
        return tuple(self._entries)

    async def refresh(self, name: str, *, force: bool = False) -> CachedProviderSnapshot:
        entry = self._entries[name]
        async with entry.lock:
            previous = entry.snapshot
            if not force and entry.next_attempt is not None and monotonic() < entry.next_attempt:
                return previous.model_copy(deep=True)
            try:
                async with asyncio.timeout(self._refresh_timeout):
                    data = deepcopy(dict(await entry.provider.fetch()))
                status = _status(name)
                entry.snapshot = CachedProviderSnapshot(
                    name=name, data=data, status=status, stale=False, fetched_at=status.updated_at
                )
            except Exception as error:
                entry.snapshot = previous.model_copy(
                    update={"stale": True, "status": _status(name, error)}
                )
            entry.next_attempt = monotonic() + entry.interval_seconds
            return entry.snapshot.model_copy(deep=True)

    async def refresh_all(self, *, force: bool = False) -> dict[str, CachedProviderSnapshot]:
        snapshots = await asyncio.gather(*(self.refresh(n, force=force) for n in self.names()))
        return {snapshot.name: snapshot for snapshot in snapshots}

    def set_timezone(self, timezone: str) -> None:
        for entry in self._entries.values():
            setter = getattr(entry.provider, "set_timezone", None)
            if callable(setter):
                setter(timezone)
                entry.next_attempt = None

    def get_data(self, name: str) -> dict[str, Any] | None:
        entry = self._entries.get(name)
        return deepcopy(entry.snapshot.data) if entry else None

    def collect_data(self, names: Iterable[str] | None = None) -> dict[str, dict[str, Any]]:
        result = {}
        for name in self.names() if names is None else names:
            entry = self._entries.get(name)
            if entry is None:
                continue
            snapshot = entry.snapshot
            if snapshot.data is not None:
                data = deepcopy(snapshot.data)
                if snapshot.stale:
                    data["_stale"] = True
                result[name] = data
        return result

    def statuses(self) -> list[ProviderStatus]:
        return [entry.snapshot.status for entry in self._entries.values()]
