"""Offline provider contract, cache, and error isolation tests."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest

from paperboard.providers import cache
from paperboard.providers.cache import ProviderRegistry
from paperboard.providers.clock import ClockProvider


async def test_clock_localizes_injected_time_and_tracks_health() -> None:
    clock = ClockProvider(now_fn=lambda: datetime(2026, 12, 22, 6, 5, tzinfo=UTC))
    assert not (await clock.health()).ok
    assert await clock.fetch() == {
        "iso": "2026-12-22T14:05:00+08:00",
        "time": "14:05",
        "date": "2026-12-22",
        "date_cn": "12月22日",
        "weekday": "Tuesday",
        "weekday_cn": "星期二",
        "timezone": "Asia/Hong_Kong",
    }
    assert (await clock.health()).ok


class Probe(cache.TrackedProvider):
    name = "probe"

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def _fetch(self) -> dict[str, Any]:
        self.calls += 1
        await asyncio.sleep(0)
        if self.calls == 2:
            raise RuntimeError("sensitive upstream response")
        return {"values": [self.calls]}


async def test_cache_interval_force_stale_recovery_and_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = ProviderRegistry()
    probe = Probe()
    registry.register(probe, 10)
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(probe)
    monkeypatch.setattr(cache, "monotonic", lambda: 0)
    assert registry.collect_data() == {}
    first, other = await asyncio.gather(registry.refresh("probe"), registry.refresh("probe"))
    assert first == other and first.data == {"values": [1]}
    assert first.fetched_at is not None and not first.stale
    first.data["values"].clear()
    failed = await registry.refresh("probe", force=True)
    assert failed.stale and failed.fetched_at == first.fetched_at
    assert failed.data == {"values": [1]}
    assert not failed.status.ok and "sensitive" not in failed.status.message
    assert registry.statuses() == [failed.status]
    assert registry.collect_data(["probe", "missing"]) == {"probe": {"values": [1], "_stale": True}}
    assert registry.get_data("probe") == failed.data
    assert await registry.refresh("probe") == failed
    monkeypatch.setattr(cache, "monotonic", lambda: 10)
    recovered = await registry.refresh("probe")
    assert recovered.status.ok and not recovered.stale
    assert registry.collect_data() == {"probe": {"values": [3]}}


async def test_refresh_all_is_concurrent_and_isolates_errors() -> None:
    started = asyncio.Event()

    class Waiting(Probe):
        async def _fetch(self) -> dict[str, Any]:
            await asyncio.wait_for(started.wait(), timeout=1)
            return {"ready": True}

    class Failing(Probe):
        name = "failing"

        async def _fetch(self) -> dict[str, Any]:
            started.set()
            raise ValueError("private")

    registry = ProviderRegistry()
    registry.register(Waiting())
    registry.register(Failing())
    results = await registry.refresh_all()
    assert results["probe"].status.ok
    assert results["failing"].stale and results["failing"].data is None
    assert registry.collect_data() == {"probe": {"ready": True}}
