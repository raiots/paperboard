"""FastAPI application factory for PaperBoard."""

import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from anyio.to_thread import run_sync
from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles

from paperboard import __version__
from paperboard.config import AppConfig, load_config
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.core.pipeline import DisplayPipeline, DisplayResult
from paperboard.drivers import create_display_driver
from paperboard.renderer.test_card import render_welcome_frame


def _welcome(driver: DisplayDriver, pipeline: DisplayPipeline) -> DisplayResult:
    return pipeline.submit_frame(render_welcome_frame(driver.size, driver.mode.value))


def create_app(config: AppConfig | None = None, driver: DisplayDriver | None = None) -> FastAPI:
    """Create a dashboard backed by a virtual or explicitly injected display."""
    app_config = config or load_config()
    display = app_config.display
    if driver is None:
        driver = create_display_driver(display)
        cooldown_path = (
            display.preview_path.parent / "waveshare-refresh.lock"
            if driver.mode == DisplayMode.WAVESHARE
            else None
        )
    else:
        cooldown_path = None
    pipeline = DisplayPipeline(
        driver, display.min_refresh_interval_seconds, cooldown_path=cooldown_path
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        try:
            if driver.mode == DisplayMode.VIRTUAL:
                await run_sync(_welcome, driver, pipeline)
            yield
        finally:
            await run_sync(pipeline.close)

    app = FastAPI(title="PaperBoard", version=__version__, lifespan=lifespan)
    app.state.config = app_config
    app.state.pipeline = pipeline
    _register_status(app, app_config, driver, pipeline)
    _register_display(app, driver, pipeline)

    web_dir = Path(__file__).resolve().parents[2] / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app


def _register_status(
    app: FastAPI, config: AppConfig, driver: DisplayDriver, pipeline: DisplayPipeline
) -> None:
    started_at = time.monotonic()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/status")
    async def status() -> dict[str, Any]:
        snapshot = await run_sync(pipeline.snapshot)
        return {
            "mode": driver.mode.value,
            "resolution": {"width": driver.size[0], "height": driver.size[1]},
            "min_refresh_interval_seconds": config.display.min_refresh_interval_seconds,
            "default_refresh_interval_seconds": config.display.default_refresh_interval_seconds,
            "active_scene": None,
            "scene_state": "idle",
            "uptime_seconds": round(time.monotonic() - started_at, 3),
            **snapshot.model_dump(mode="json"),
        }

    @app.get("/api/v1/config")
    async def public_config() -> dict[str, Any]:
        return config.to_public_dict()


def _register_display(app: FastAPI, driver: DisplayDriver, pipeline: DisplayPipeline) -> None:
    @app.get("/api/v1/preview")
    async def preview() -> Response:
        png, frame_hash = await run_sync(pipeline.preview)
        # ASGI clients can omit lifespan startup. Never wake physical hardware on GET.
        if (
            png is None
            and driver.mode == DisplayMode.VIRTUAL
            and (await run_sync(pipeline.snapshot)).last_error is None
        ):
            await run_sync(_welcome, driver, pipeline)
            png, frame_hash = await run_sync(pipeline.preview)
        if png is None or frame_hash is None:
            raise HTTPException(status_code=404, detail="No preview available")
        return Response(
            content=png,
            media_type="image/png",
            headers={"Cache-Control": "no-store", "X-PaperBoard-Frame-Hash": frame_hash},
        )

    @app.post("/api/v1/refresh")
    async def refresh() -> DisplayResult:
        return await run_sync(_welcome, driver, pipeline)
