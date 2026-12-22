"""Offline provider contract, cache, and error isolation tests."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from paperboard.config import AppConfig
from paperboard.providers import build_provider_registry, cache
from paperboard.providers.beszel import BeszelProvider
from paperboard.providers.cache import ProviderRegistry
from paperboard.providers.clock import ClockProvider
from paperboard.providers.vikunja import VikunjaProvider
from paperboard.providers.weather import WeatherProvider


@pytest.fixture(autouse=True)
def _isolate_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)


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


async def test_open_meteo_contract_and_upcoming_hours() -> None:
    def forecast(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url.copy_with(query=None)) == "https://api.open-meteo.com/v1/forecast"
        assert request.extensions["timeout"]["read"] == 10.0
        assert dict(request.url.params) == {
            "latitude": "22.3364",
            "longitude": "114.2655",
            "timezone": "Asia/Hong_Kong",
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
            "wind_speed_10m,weather_code,precipitation",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "hourly": "temperature_2m,precipitation_probability",
            "forecast_days": "1",
        }
        return httpx.Response(
            200,
            json={
                "current": {
                    "time": "2026-12-22T14:15",
                    "temperature_2m": 23.5,
                    "apparent_temperature": 25,
                    "relative_humidity_2m": 70,
                    "wind_speed_10m": 10,
                    "weather_code": 61,
                    "precipitation": 0,
                },
                "daily": {
                    "temperature_2m_max": [26],
                    "temperature_2m_min": [20],
                    "precipitation_probability_max": [60],
                },
                "hourly": {
                    "time": [f"2026-12-22T{h}:00" for h in range(14, 23)],
                    "temperature_2m": [23, 24, None, 23, 22, 21, 20, 20, 19],
                    "precipitation_probability": [10, 0],
                },
            },
        )

    data = await WeatherProvider(transport=httpx.MockTransport(forecast)).fetch()
    assert data == {
        "location": "HKUST Clear Water Bay",
        "temperature_c": 23.5,
        "apparent_c": 25.0,
        "humidity_pct": 70,
        "wind_kmh": 10.0,
        "weather_code": 61,
        "condition": "Rain",
        "high_c": 26.0,
        "low_c": 20.0,
        "rain_prob_pct": 60,
        "precipitation_mm": 0.0,
        "updated_at": "2026-12-22T14:15:00+08:00",
        "hourly": [
            {"time": f"{h}:00", "temp_c": t, "rain_prob_pct": 0 if h == 15 else None}
            for h, t in zip([15, 17, 18, 19, 20, 21], [24, 23, 22, 21, 20, 20], strict=True)
        ],
    }


@pytest.mark.parametrize(
    ("code", "label"),
    [
        (0, "Clear"),
        (2, "Partly cloudy"),
        (3, "Overcast"),
        (56, "Drizzle"),
        (82, "Showers"),
        (99, "Thunderstorm"),
        (100, "Unknown"),
    ],
)
async def test_weather_optional_fields(code: int, label: str) -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"current": {"temperature_2m": 0, "weather_code": code}})
    )
    data = await WeatherProvider(transport=transport).fetch()
    assert data["condition"] == label and data["hourly"] == []
    assert data["apparent_c"] is None and data["rain_prob_pct"] is None


async def test_vikunja_pagination_order_counts_and_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_TOKEN", "fixture")
    due = "2001-01-01T00:00:00Z"

    def tasks(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture"
        assert request.method == "GET" and request.url.path == "/api/v1/tasks"
        params = dict(request.url.params)
        page = params.pop("page", "1")
        assert params == {
            "filter": "done = false",
            "sort_by[]": "due_date",
            "order_by[]": "asc",
        }
        return httpx.Response(
            200,
            headers={"x-pagination-total-pages": "2"},
            json=[
                {"id": 5, "title": "None", "due_date": None},
                {"id": 6, "done": True, "due_date": due},
                {"id": 3, "title": "Low", "priority": 1, "due_date": due},
                {"id": 4, "title": "Unset", "priority": 5, "due_date": "0001-01-01T00:00:00Z"},
            ]
            if page == "1"
            else [
                {"id": 2, "title": "High", "priority": 3, "due_date": due},
                {
                    "id": 1,
                    "title": "First",
                    "priority": 3,
                    "due_date": "2001-01-01T08:00:00+08:00",
                    "project": {"title": "PaperBoard"},
                },
                {"id": 7, "title": "Future", "due_date": "2999-01-01T00:00:00Z"},
            ],
        )

    provider = VikunjaProvider(
        "https://tasks.test/",
        token_env="TEST_TOKEN",
        max_tasks=5,
        transport=httpx.MockTransport(tasks),
    )
    data = await provider.fetch()
    assert data["total_open"] == 6 and data["overdue_count"] == 3
    assert [task["id"] for task in data["tasks"]] == [1, 2, 3, 7, 4]
    assert data["tasks"][0] == {
        "id": 1,
        "title": "First",
        "priority": 3,
        "due_date": "2001-01-01T08:00:00+08:00",
        "overdue": True,
        "done": False,
        "project": "PaperBoard",
    }
    assert data["tasks"][-1]["due_date"] is None and not data["tasks"][-1]["overdue"]


async def test_vikunja_legacy_endpoint_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_TOKEN", "fixture")
    seen_paths: list[str] = []

    def tasks(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        if request.url.path == "/api/v1/tasks":
            return httpx.Response(404)
        assert request.url.path == "/api/v1/tasks/all"
        return httpx.Response(200, json=[{"id": 9, "title": "Legacy", "done": False}])

    provider = VikunjaProvider(
        "https://tasks.test",
        token_env="TEST_TOKEN",
        transport=httpx.MockTransport(tasks),
    )
    data = await provider.fetch()
    assert seen_paths == ["/api/v1/tasks", "/api/v1/tasks/all"]
    assert data["total_open"] == 1 and data["tasks"][0]["title"] == "Legacy"


async def test_vikunja_unconfigured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VIKUNJA_API_TOKEN", raising=False)
    provider = VikunjaProvider("https://tasks.test")
    with pytest.raises(RuntimeError, match=r"^Vikunja not configured$"):
        await provider.fetch()
    assert not (await provider.health()).ok
    registry = ProviderRegistry()
    registry.register(provider)
    assert (await registry.refresh("vikunja")).status.message == "Not configured"


async def test_beszel_direct_token_and_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_TOKEN", "fixture")

    def records(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.headers["Authorization"] == "fixture"
        assert request.url.path == "/api/collections/systems/records"
        assert request.url.params["perPage"] == "50"
        assert request.extensions["timeout"]["read"] == 3
        if "page" in request.url.params:
            assert request.url.params["page"] == "2"
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"id": "c", "name": "C", "status": "paused"},
                        {"id": "d", "name": "D", "status": "pending"},
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "totalPages": 2,
                "items": [
                    {
                        "id": "a",
                        "name": "A",
                        "status": "up",
                        "info": {"cpu": 0, "mp": 1.2, "dp": 2, "t": 40.5, "u": 60, "ignored": 90},
                    },
                    {"id": "b", "name": "B", "status": "down", "info": None},
                ],
            },
        )

    provider = BeszelProvider(
        "https://hub.test/",
        token_env="TEST_TOKEN",
        timeout_seconds=3,
        transport=httpx.MockTransport(records),
    )
    data = await provider.fetch()
    assert (data["total"], data["online"], data["offline"]) == (4, 1, 1)
    assert data["systems"][0] == {
        "id": "a",
        "name": "A",
        "status": "up",
        "cpu_pct": 0.0,
        "mem_pct": 1.2,
        "disk_pct": 2.0,
        "temp_c": 40.5,
        "uptime_seconds": 60,
    }
    assert data["systems"][1]["cpu_pct"] is None


@pytest.mark.parametrize("fallback_status", [400, 404])
async def test_beszel_login_cache_and_renewal(
    monkeypatch: pytest.MonkeyPatch, fallback_status: int
) -> None:
    monkeypatch.delenv("BESZEL_API_TOKEN", raising=False)
    monkeypatch.setenv("BESZEL_IDENTITY", "identity")
    monkeypatch.setenv("BESZEL_PASSWORD", "fixture")
    tokens = []
    logins = []

    def hub(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert json.loads(request.content) == {"identity": "identity", "password": "fixture"}
            collection = request.url.path.split("/")[3]
            assert request.url.path == f"/api/collections/{collection}/auth-with-password"
            logins.append(collection)
            if collection == "users":
                return httpx.Response(fallback_status)
            return httpx.Response(200, json={"token": str(len(logins))})
        tokens.append(request.headers["Authorization"])
        if len(tokens) == 2:
            return httpx.Response(401)
        return httpx.Response(200, json={"items": []})

    provider = BeszelProvider("https://hub.test", transport=httpx.MockTransport(hub))
    for _ in range(3):
        assert (await provider.fetch())["systems"] == []
    assert logins == ["users", "_superusers", "users", "_superusers"]
    assert tokens == ["2", "2", "4", "4"]


async def test_beszel_retry_is_bounded_and_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BESZEL_API_TOKEN", raising=False)
    monkeypatch.setenv("TEST_ID", "identity")
    monkeypatch.setenv("TEST_PASS", "fixture")
    calls = []

    def denied(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.method == "POST":
            return httpx.Response(200, json={"token": "private"})
        return httpx.Response(401, text="sensitive")

    provider = BeszelProvider(
        "https://hub.test",
        identity_env="TEST_ID",
        password_env="TEST_PASS",
        transport=httpx.MockTransport(denied),
    )
    registry = ProviderRegistry()
    registry.register(provider)
    failure = await registry.refresh("beszel")
    assert calls == ["POST", "GET", "POST", "GET"]
    assert failure.stale and failure.status.message == "HTTP 401"
    assert (await provider.health()).message == "HTTP 401"


async def test_factory_defaults_and_unconfigured_services() -> None:
    registry = build_provider_registry(AppConfig(timezone="UTC"))
    assert registry.names() == ("clock",)
    await registry.refresh_all()
    assert registry.collect_data()["clock"]["timezone"] == "UTC"
    registry = build_provider_registry(
        AppConfig(
            providers={
                "clock": {"enabled": False},
                "weather": {"enabled": False},
                "beszel": {"enabled": True},
                "vikunja": {"enabled": True},
                "custom": {"enabled": True},
            }
        )
    )
    assert registry.names() == ("vikunja", "beszel")
    await registry.refresh_all()
    assert all(s.message == "Not configured" for s in registry.statuses())
    assert registry.collect_data() == {}


async def test_factory_intervals(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    async def record(provider: cache.TrackedProvider) -> dict[str, Any]:
        calls.append(provider.name)
        return {}

    monkeypatch.setattr(cache.TrackedProvider, "fetch", record)
    registry = build_provider_registry(
        AppConfig(
            providers={
                name: {"enabled": True} for name in ("clock", "weather", "vikunja", "beszel")
            }
        )
    )
    for seconds, expected in [
        (0, ["clock", "weather", "vikunja", "beszel"]),
        (29, []),
        (30, ["clock"]),
        (60, ["clock", "beszel"]),
        (300, ["clock", "vikunja", "beszel"]),
        (1800, ["clock", "weather", "vikunja", "beszel"]),
    ]:
        monkeypatch.setattr(cache, "monotonic", lambda seconds=seconds: seconds)
        calls.clear()
        await registry.refresh_all()
        assert calls == expected


async def test_factory_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = build_provider_registry(
        AppConfig(
            providers={
                "clock": {"timezone": "UTC", "interval_seconds": 0},
                "vikunja": {
                    "enabled": True,
                    "token_env": "TASK_TOKEN",
                    "base_url": "https://tasks.test",
                    "max_tasks": 1,
                    "timeout_seconds": 2.5,
                },
            }
        )
    )
    monkeypatch.setenv("TASK_TOKEN", "fixture")

    async def respond(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture"
        assert request.extensions["timeout"]["read"] == 2.5
        return httpx.Response(200, json=[{"id": 1, "title": "A"}, {"id": 2, "title": "B"}])

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    await registry.refresh_all()
    data = registry.collect_data()
    assert data["clock"]["timezone"] == "UTC"
    assert len(data["vikunja"]["tasks"]) == 1


async def test_weather_timeout_and_invalid_payload_preserve_last_forecast() -> None:
    calls = 0

    async def forecast(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 2:
            await asyncio.Event().wait()
        if calls == 3:
            return httpx.Response(200, json={"current": {"weather_code": 0}})
        return httpx.Response(200, json={"current": {"temperature_2m": 22, "weather_code": 0}})

    weather = WeatherProvider(timeout_seconds=0.05, transport=httpx.MockTransport(forecast))
    registry = ProviderRegistry()
    registry.register(weather)
    registry.register(ClockProvider())
    first = await registry.refresh("weather")
    assert first.status.ok
    async with asyncio.timeout(2):
        for message in ("Request timed out", "Fetch failed"):
            results = await registry.refresh_all(force=True)
            assert results["clock"].status.ok
            failed = results["weather"]
            assert failed.status.message == message and failed.stale
            assert failed.fetched_at == first.fetched_at and failed.data == first.data
    assert (await registry.refresh("weather", force=True)).status.ok


async def test_registry_per_provider_timeout_and_timezone_sync() -> None:
    class SlowProvider:
        name = "slow"

        async def fetch(self) -> dict[str, Any]:
            await asyncio.Event().wait()
            return {}

        async def health(self) -> Any:
            return None

    registry = ProviderRegistry(refresh_timeout_seconds=0.05)
    registry.register(ClockProvider("Asia/Hong_Kong"))
    registry.register(SlowProvider(), interval_seconds=60)
    results = await registry.refresh_all(force=True)
    assert results["clock"].status.ok
    assert results["clock"].data and results["clock"].data["timezone"] == "Asia/Hong_Kong"
    assert not results["slow"].status.ok
    assert results["slow"].status.message == "Request timed out"
    assert results["slow"].stale

    registry.set_timezone("UTC")
    updated = await registry.refresh("clock")
    assert updated.data and updated.data["timezone"] == "UTC"
