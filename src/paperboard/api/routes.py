"""Control routes. Sync handlers run in Starlette's AnyIO worker pool."""

from datetime import timedelta
from io import BytesIO
from typing import Any

from anyio.to_thread import run_sync
from fastapi import APIRouter, HTTPException, Request, Response
from PIL import Image

from paperboard.api import Display, Manual, SceneEnabled, Settings, read_form, save_upload
from paperboard.core.pipeline import DisplayResult
from paperboard.renderer.palette import compute_frame_hash, prepare_frame, render_calibrated_preview
from paperboard.scheduler import DisplayController, Selection


def _receipt(
    control: DisplayController,
    selection: Selection,
    result: DisplayResult | None,
    accepted: bool = True,
) -> dict[str, Any]:
    retry = result.retry_after_seconds if result else None
    eta = control.scheduler.now() + timedelta(seconds=retry) if retry is not None else None
    expiry = selection.temporary.expires_at if selection.temporary else None
    return dict(
        accepted=accepted,
        status=result.status if result else "deferred" if accepted else "rejected",
        scene=selection.scene,
        frame_hash=result.frame_hash if result else None,
        pending_refresh=accepted and (result is None or result.status in ("rate_limited", "error")),
        estimated_display_at=None if eta and expiry and eta >= expiry else eta,
        retry_after_seconds=retry,
        expires_at=expiry,
    )


def _display(control: DisplayController, request: Display) -> dict[str, Any]:
    with control.lock:
        scheduler = control.scheduler
        scene = request.scene if request.type == "scene" else request.type
        if not scene or not scheduler.registry.enabled(scene):
            raise HTTPException(422, "Unknown or disabled scene")
        payload = request.model_dump(
            exclude_none=True, exclude={"type", "scene", "priority", "duration", "image_id"}
        )
        if request.image_id is not None:
            path = scheduler.store.upload_path(request.image_id)
            if not path or not path.is_file():
                raise HTTPException(404, "Image unavailable")
            payload["image_path"] = str(path)
        accepted = scheduler.submit_temporary(scene, payload, request.priority, request.duration)
        selected = scheduler.current()
        if not accepted:
            return _receipt(control, selected, None, False)
        return _receipt(control, selected, control.refresh())


def png_response(png: bytes, frame_hash: str) -> Response:
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store", "X-PaperBoard-Frame-Hash": frame_hash},
    )


def frame_response(frame: Image.Image, raw: bool, frame_hash: str | None = None) -> Response:
    """Encode a canonical frame for diagnostics or for a measured-color preview."""
    stream = BytesIO()
    image = frame if raw else render_calibrated_preview(frame)
    image.save(stream, format="PNG")
    return png_response(stream.getvalue(), frame_hash or compute_frame_hash(frame))


def _scene_preview(control: DisplayController, scene_name: str, raw: bool) -> Response:
    try:
        image = control.render_scene(Selection(scene_name, "automatic"), (600, 400))
    except KeyError as exc:
        raise HTTPException(404, "Unknown scene") from exc
    return frame_response(prepare_frame(image), raw)


def control_routes(control: DisplayController) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/scenes")
    def scenes() -> dict[str, Any]:
        with control.lock:
            scheduler = control.scheduler
            return {"scenes": scheduler.registry.metadata(), **scheduler.current().metadata()}

    @router.get("/scenes/{scene_name}/preview")
    async def scene_preview(scene_name: str, raw: bool = False) -> Response:
        return await run_sync(_scene_preview, control, scene_name, raw)

    @router.post("/scenes/{scene_name}/enabled")
    def set_enabled(scene_name: str, request: SceneEnabled) -> dict[str, Any]:
        with control.lock:
            try:
                control.scheduler.set_enabled(scene_name, request.enabled)
            except KeyError as exc:
                raise HTTPException(404, "Unknown scene") from exc
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            return scenes()

    @router.get("/uploads")
    def uploads() -> dict[str, list[dict[str, str]]]:
        return {"uploads": control.scheduler.store.list_uploads()}

    @router.get("/providers")
    def providers() -> list[Any]:
        return control.providers.statuses() if control.providers else []

    @router.post("/display")
    async def display(request: Display) -> dict[str, Any]:
        return await run_sync(_display, control, request)

    @router.post("/upload")
    async def upload(request: Request) -> dict[str, Any]:
        body = await read_form(request)
        store = await run_sync(lambda: control.scheduler.store)
        image_id, filename, options = await run_sync(save_upload, store, body)
        response: dict[str, Any] = dict(image_id=image_id, filename=filename)
        if options.display:
            command = Display(
                type="custom", image_id=image_id, **options.model_dump(exclude={"display"})
            )
            response.update(await run_sync(_display, control, command))
        return response

    @router.post("/scene")
    def manual(request: Manual) -> dict[str, Any]:
        with control.lock:
            scheduler = control.scheduler
            if not scheduler.registry.enabled(request.scene):
                raise HTTPException(422, "Unknown or disabled scene")
            scheduler.set_manual(request.scene)
            if not request.refresh:
                control.defer()
            return _receipt(
                control, scheduler.current(), control.refresh() if request.refresh else None
            )

    @router.post("/resume")
    def resume() -> dict[str, Any]:
        with control.lock:
            control.scheduler.resume_automatic()
            return _receipt(control, control.scheduler.current(), control.refresh())

    @router.get("/config")
    def public_config() -> dict[str, Any]:
        return control.config.to_public_dict()

    @router.put("/config")
    def configure(request: Settings) -> dict[str, Any]:
        with control.lock:
            config = request.apply(control.config)
            scheduler = control.scheduler
            for entry in config.schedule:
                if entry.start.tzinfo or entry.end.tzinfo:
                    raise HTTPException(422, "Schedule times must be local")
                try:
                    scheduler.registry.get(entry.scene)
                except KeyError as exc:
                    raise HTTPException(422, "Unknown scene") from exc
            try:
                control.configure(config)
            except ValueError as exc:
                raise HTTPException(422, "Unsafe refresh interval") from exc
            return config.to_public_dict()

    return router
