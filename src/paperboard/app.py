"""FastAPI application and the single scheduled display worker."""

import inspect
import logging
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Any

import anyio
from anyio.to_thread import run_sync
from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.types import Scope

from paperboard import __version__
from paperboard.api.routes import control_routes, frame_response, png_response
from paperboard.config import AppConfig, load_config
from paperboard.contracts import DisplayDriver, DisplayMode
from paperboard.core.pipeline import DisplayResult
from paperboard.drivers import create_display_driver
from paperboard.providers import build_provider_registry
from paperboard.renderer.palette import prepare_frame
from paperboard.scheduler import DisplayController, ProviderCache


class _RevalidatingStaticFiles(StaticFiles):
    """Require ETag/Last-Modified revalidation so updated ES modules load immediately."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


async def _refresh_providers(control: DisplayController) -> None:
    refresh = getattr(control.providers, "refresh_all", None)
    if inspect.iscoroutinefunction(refresh):
        try:
            await refresh()
        except Exception:
            logging.warning("Provider refresh failed; retaining cached snapshots")


async def _poll_providers(control: DisplayController) -> None:
    # The registry owns each provider's cadence and request coalescing.
    while True:
        await anyio.sleep(5)
        await _refresh_providers(control)


async def _run(control: DisplayController) -> None:
    while True:
        await anyio.sleep(1)
        try:
            await run_sync(control.tick)
        except Exception:
            logging.exception("Schedule tick failed")
            await anyio.sleep(15)


def create_app(
    config: AppConfig | None = None,
    driver: DisplayDriver | None = None,
    provider_registry: ProviderCache | None = None,
    state_path: Path | str | None = None,
) -> FastAPI:
    app_config = config or load_config()
    display = app_config.display
    cooldown = None
    if driver is None:
        driver = create_display_driver(display)
        if driver.mode == DisplayMode.WAVESHARE:
            cooldown = display.preview_path.parent / "waveshare-refresh.lock"
    providers = (
        provider_registry if provider_registry is not None else build_provider_registry(app_config)
    )
    path = Path(state_path) if state_path else display.preview_path.parent / "paperboard.db"
    control = DisplayController(app_config, driver, providers, path, cooldown)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        try:
            await _refresh_providers(control)
            await run_sync(control.start)
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(_run, control)
                tasks.start_soon(_poll_providers, control)
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            await run_sync(control.pipeline.close)

    app = FastAPI(title="PaperBoard", version=__version__, lifespan=lifespan)
    app.state.config = app_config
    app.state.pipeline = control.pipeline
    app.state.control = control
    app.include_router(control_routes(control))
    _register_status(app, control)
    web_dir = Path(__file__).resolve().parents[2] / "web"
    if web_dir.is_dir():
        app.mount("/", _RevalidatingStaticFiles(directory=web_dir, html=True), name="web")
    return app


def _preview(control: DisplayController, raw: bool) -> Response:
    with control.lock:
        pipeline = control.pipeline
        snapshot = pipeline.snapshot()
        if (
            not snapshot.preview_available
            and not snapshot.last_error
            and control.driver.mode == DisplayMode.VIRTUAL
        ):
            control.refresh()
        png, frame_hash = pipeline.preview()
        if png is None or frame_hash is None:
            raise HTTPException(404, "No preview available")
        selected = control.scheduler.current()
        pending = control.render(selected) if selected != control.last or control.pending else None

    if pending is not None:
        return frame_response(prepare_frame(pending, control.driver.size), raw)
    if raw:
        return png_response(png, frame_hash)
    with Image.open(BytesIO(png)) as frame:
        return frame_response(frame, raw, frame_hash)


def _register_status(app: FastAPI, control: DisplayController) -> None:
    started_at = time.monotonic()
    driver = control.driver

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/status")
    def status() -> dict[str, Any]:
        selection = control.scheduler.current()
        display = control.config.display
        snapshot = control.pipeline.snapshot().model_dump(mode="json")
        if snapshot["last_error"] and driver.mode == DisplayMode.WAVESHARE:
            snapshot["last_error"] = "display_failed"
        return dict(
            mode=driver.mode.value,
            rotation=display.rotation,
            resolution=dict(width=driver.size[0], height=driver.size[1]),
            min_refresh_interval_seconds=display.min_refresh_interval_seconds,
            default_refresh_interval_seconds=display.default_refresh_interval_seconds,
            next_attempt_seconds=max(0, control.next_attempt - time.monotonic()),
            pending_refresh=control.pending or selection != control.last,
            active_scene=selection.scene,
            scene_state="temporary" if selection.temporary else selection.schedule_mode,
            temporary_expires_at=selection.metadata()["temporary_expires_at"],
            uptime_seconds=round(time.monotonic() - started_at, 3),
            **snapshot,
        )

    @app.get("/api/v1/preview")
    async def preview(raw: bool = False) -> Response:
        return await run_sync(_preview, control, raw)

    @app.post("/api/v1/refresh")
    async def refresh() -> DisplayResult:
        result = await run_sync(control.refresh)
        if result.error and driver.mode == DisplayMode.WAVESHARE:
            return result.model_copy(update={"error": "display_failed"})
        return result
