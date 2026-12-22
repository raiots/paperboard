"""One atomically replaced JSON schedule and an append-only upload index."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class TemporaryOverride(BaseModel):
    model_config = ConfigDict(frozen=True)
    scene: str
    priority: int
    payload: dict[str, Any]
    expires_at: datetime
    created_at: datetime


class RuntimeState(BaseModel):
    model_config = ConfigDict(frozen=True)
    display_rotation: Literal[0, 180] | None = None
    schedule_mode: Literal["automatic", "manual"] = "automatic"
    manual_scene: str | None = None
    temporary_override: TemporaryOverride | None = None
    disabled_scenes: tuple[str, ...] = ()


class StateStore:
    def __init__(self, path: str | Path = "data/paperboard.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runtime_state(
                    id INTEGER PRIMARY KEY CHECK(id = 1), data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS uploads(
                    id TEXT PRIMARY KEY, filename TEXT NOT NULL,
                    path TEXT NOT NULL, created_at TEXT NOT NULL);
            """)

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    def load_state(self) -> RuntimeState:
        with self._connection() as db:
            row = db.execute("SELECT data FROM runtime_state WHERE id=1").fetchone()
        return RuntimeState.model_validate_json(row[0]) if row else RuntimeState()

    def save_state(self, state: RuntimeState) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO runtime_state VALUES (1,?)", (state.model_dump_json(),)
            )

    def record_upload(self, image_id: str, filename: str, path: Path) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT INTO uploads VALUES (?,?,?,?)",
                (image_id, filename, str(path.resolve()), datetime.now(UTC).isoformat()),
            )

    def upload_path(self, image_id: str) -> Path | None:
        with self._connection() as db:
            row = db.execute("SELECT path FROM uploads WHERE id=?", (image_id,)).fetchone()
        return Path(row[0]) if row else None

    def list_uploads(self, limit: int = 20) -> list[dict[str, str]]:
        uploads: list[dict[str, str]] = []
        with self._connection() as db:
            rows = db.execute(
                "SELECT id, filename, created_at, path FROM uploads "
                "ORDER BY created_at DESC, rowid DESC"
            )
            for image_id, filename, created_at, path in rows:
                if len(uploads) >= limit:
                    break
                if Path(path).is_file():
                    uploads.append(
                        dict(image_id=image_id, filename=filename, created_at=created_at)
                    )
        return uploads
