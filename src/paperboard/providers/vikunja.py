"""Vikunja open tasks ordered by due date, priority, and ID."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx

from paperboard.config_io import read_secret_env
from paperboard.providers.cache import NotConfiguredError, TrackedProvider

_V2_QUERY = {
    "filter": "done = false",
    "sort_by[]": "due_date",
    "order_by[]": "asc",
}
_LEGACY_QUERY = {
    "filter_by[]": "done",
    "filter_value[]": "false",
    "filter_comparator[]": "equals",
    "sort_by[]": "due_date",
    "order_by[]": "asc",
}


def _due_date(value: str | None) -> datetime | None:
    if not value or value.startswith("0001-01-01"):
        return None
    due = datetime.fromisoformat(value)
    return due if due.tzinfo else due.replace(tzinfo=UTC)


def _normalize(tasks: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    now = datetime.now(UTC)
    ordered = []
    for item in tasks:
        if item.get("done"):
            continue
        due = _due_date(item.get("due_date"))
        priority = int(item.get("priority") or 0)
        task_id = int(item["id"])
        project = item.get("project") or item.get("project_title")
        if isinstance(project, dict):
            project = project.get("title") or project.get("name")
        task = {
            "id": task_id,
            "title": str(item["title"]),
            "done": False,
            "priority": priority,
            "due_date": item["due_date"] if due else None,
            "overdue": due is not None and due < now,
            "project": str(project) if project else None,
        }
        key = (due is None, due, -priority, task_id)
        ordered.append((key, task))
    ordered.sort(key=lambda pair: pair[0])
    return {
        "total_open": len(ordered),
        "overdue_count": sum(1 for _, task in ordered if task["overdue"]),
        "tasks": [task for _, task in ordered[:limit]],
        "updated_at": now.isoformat(),
    }


class VikunjaProvider(TrackedProvider):
    name = "vikunja"

    def __init__(
        self,
        base_url: str = "",
        token_env: str = "VIKUNJA_API_TOKEN",
        max_tasks: int = 12,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__()
        self._base = base_url.strip().rstrip("/")
        self._token_env = token_env
        self._limit = max(0, max_tasks)
        self._timeout = timeout_seconds
        self._transport = transport

    async def _fetch(self) -> dict[str, Any]:
        token = read_secret_env(self._token_env)
        if not self._base or not token:
            raise NotConfiguredError("Vikunja not configured")
        async with (
            asyncio.timeout(self._timeout),
            httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
                headers={"Authorization": f"Bearer {token}"},
            ) as client,
        ):
            endpoint = f"{self._base}/api/v1/tasks"
            query = _V2_QUERY
            tasks = []
            page = 1
            while True:
                params = query if page == 1 else {**query, "page": str(page)}
                response = await client.get(endpoint, params=params)
                if page == 1 and response.status_code in (404, 405):
                    endpoint = f"{self._base}/api/v1/tasks/all"
                    query = _LEGACY_QUERY
                    response = await client.get(endpoint, params=query)
                response.raise_for_status()
                items = response.json()
                if items is None:
                    items = []
                if not isinstance(items, list):
                    raise ValueError("Expected a task list")
                tasks.extend(items)
                if page >= int(response.headers.get("x-pagination-total-pages", "1")):
                    break
                page += 1
        return _normalize(tasks, self._limit)
