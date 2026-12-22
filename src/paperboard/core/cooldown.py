"""Cross-process file lock and persistent cooldown for physical display refreshes."""

import fcntl
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO


class RefreshCooldownGuard:
    """Serialize physical refreshes across processes and persist the last refresh timestamp."""

    def __init__(self, path: Path, wall_clock_fn: Callable[[], float] = time.time) -> None:
        self._path = path
        self._wall_clock = wall_clock_fn

    @contextmanager
    def locked(self) -> Generator["CooldownHandle"]:
        """Hold an exclusive OS file lock while checking and updating refresh cooldown."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield CooldownHandle(handle, self._wall_clock)
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


class CooldownHandle:
    """Read and update the persisted wall-clock timestamp while holding the file lock."""

    def __init__(self, handle: TextIO, wall_clock_fn: Callable[[], float]) -> None:
        self._handle = handle
        self._wall_clock = wall_clock_fn

    def remaining_seconds(self, min_interval_seconds: int) -> float:
        last = self._read_timestamp()
        if last is None:
            return 0.0
        elapsed = self._wall_clock() - last
        if elapsed < 0:
            # Clock jumped backward; conservatively enforce full interval once.
            return float(min_interval_seconds)
        return max(0.0, min_interval_seconds - elapsed)

    def mark_refreshed(self) -> None:
        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(f"{self._wall_clock():.6f}\n")
        self._handle.flush()

    def _read_timestamp(self) -> float | None:
        self._handle.seek(0)
        raw = self._handle.read().strip()
        if not raw:
            return None
        try:
            return float(raw)
        except ValueError:
            return None
