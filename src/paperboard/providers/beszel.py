"""Beszel system metrics with PocketBase token or password authentication."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

from paperboard.config_io import read_secret_env
from paperboard.providers.cache import NotConfiguredError, TrackedProvider


class _Metrics(BaseModel):
    cpu_pct: float | None = Field(None, alias="cpu")
    mem_pct: float | None = Field(None, alias="mp")
    disk_pct: float | None = Field(None, alias="dp")
    temp_c: float | None = Field(None, alias="t")
    uptime_seconds: int | None = Field(None, alias="u")


def _system(item: dict[str, Any]) -> dict[str, Any]:
    metrics = _Metrics.model_validate(item.get("info") or {})
    return {
        "id": str(item["id"]),
        "name": str(item["name"]),
        "status": str(item["status"]),
        **metrics.model_dump(),
    }


class BeszelProvider(TrackedProvider):
    name = "beszel"

    def __init__(
        self,
        base_url: str = "",
        token_env: str = "BESZEL_API_TOKEN",
        identity_env: str = "BESZEL_IDENTITY",
        password_env: str = "BESZEL_PASSWORD",
        auth_collection: str = "users",
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__()
        self._base = base_url.strip().rstrip("/")
        self._token_env = token_env
        self._identity_env = identity_env
        self._password_env = password_env
        self._collection = auth_collection
        self._timeout = timeout_seconds
        self._transport = transport
        self._jwt: str | None = None

    async def _login(self, client: httpx.AsyncClient) -> str:
        identity = read_secret_env(self._identity_env)
        password = read_secret_env(self._password_env)
        if not identity or not password:
            raise NotConfiguredError("Beszel not configured")
        body = {"identity": identity, "password": password}
        endpoint = f"{self._base}/api/collections"
        response = await client.post(f"{endpoint}/{self._collection}/auth-with-password", json=body)
        if self._collection == "users" and response.status_code in (400, 404):
            response = await client.post(f"{endpoint}/_superusers/auth-with-password", json=body)
        response.raise_for_status()
        token = response.json()["token"]
        if not isinstance(token, str) or not token:
            raise ValueError("Missing Beszel token")
        self._jwt = token
        return token

    async def _systems(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        direct = read_secret_env(self._token_env)
        token = direct or self._jwt or await self._login(client)
        retried = False
        systems = []
        page = 1
        while True:
            params = {"perPage": 50}
            if page > 1:
                params["page"] = page
            response = await client.get(
                f"{self._base}/api/collections/systems/records",
                params=params,
                headers={"Authorization": token},
            )
            if response.status_code == 401 and not direct:
                self._jwt = None
                if not retried:
                    retried = True
                    token = await self._login(client)
                    continue
            response.raise_for_status()
            data = response.json()
            systems.extend(_system(item) for item in data["items"])
            if page >= data.get("totalPages", 1):
                return systems
            page += 1

    async def _fetch(self) -> dict[str, Any]:
        if not self._base:
            raise NotConfiguredError("Beszel not configured")
        async with (
            asyncio.timeout(self._timeout),
            httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client,
        ):
            systems = await self._systems(client)
        return {
            "total": len(systems),
            "online": sum(item["status"] == "up" for item in systems),
            "offline": sum(item["status"] == "down" for item in systems),
            "systems": systems,
            "updated_at": datetime.now(UTC).isoformat(),
        }
