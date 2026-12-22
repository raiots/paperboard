"""Locale-independent clock fields for scenes."""

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from paperboard.providers.cache import TrackedProvider

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class ClockProvider(TrackedProvider):
    name = "clock"

    def __init__(
        self, timezone: str = "Asia/Hong_Kong", now_fn: Callable[[], datetime] | None = None
    ) -> None:
        super().__init__()
        self._zone = ZoneInfo(timezone)
        self._custom_now = now_fn

    def set_timezone(self, timezone: str) -> None:
        self._zone = ZoneInfo(timezone)

    async def _fetch(self) -> dict[str, str]:
        now = self._custom_now() if self._custom_now is not None else datetime.now(self._zone)
        if now.tzinfo is None:
            now = now.replace(tzinfo=self._zone)
        now = now.astimezone(self._zone)
        return {
            "iso": now.isoformat(),
            "date": now.date().isoformat(),
            "date_cn": f"{now.month}月{now.day}日",
            "weekday": _WEEKDAYS[now.weekday()],
            "weekday_cn": "星期" + "一二三四五六日"[now.weekday()],
            "time": now.strftime("%H:%M"),
            "timezone": self._zone.key,
        }
