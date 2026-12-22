"""FastAPI application factory for the PaperBoard baseline service."""

import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from paperboard import __version__
from paperboard.config import AppConfig, load_config


def create_app(config: AppConfig | None = None) -> FastAPI:
    """Create the API and static dashboard application."""
    app_config = config or load_config()
    started_at = time.monotonic()
    app = FastAPI(title="PaperBoard", version=__version__)
    app.state.config = app_config

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/status")
    async def status() -> dict[str, Any]:
        return {
            "mode": app_config.display.mode.value,
            "resolution": {
                "width": app_config.display.width,
                "height": app_config.display.height,
            },
            "min_refresh_interval_seconds": app_config.display.min_refresh_interval_seconds,
            "default_refresh_interval_seconds": app_config.display.default_refresh_interval_seconds,
            "active_scene": None,
            "scene_state": "idle",
            "uptime_seconds": round(time.monotonic() - started_at, 3),
        }

    @app.get("/api/v1/config")
    async def public_config() -> dict[str, Any]:
        return app_config.to_public_dict()

    web_dir = Path(__file__).resolve().parents[2] / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
