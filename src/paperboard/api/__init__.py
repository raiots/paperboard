"""Validated control requests and bounded multipart ingestion."""

from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from io import BytesIO
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from paperboard.config import AppConfig, ScheduleEntry
from paperboard.storage import StateStore

MAX_IMAGE_BYTES = 10 * 1024 * 1024


class ControlModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=4096)


class Timing(ControlModel):
    priority: int = 50
    duration: int = Field(default=1800, gt=0, le=2**31 - 1)
    caption: str | None = None
    fit: Literal["cover", "contain"] = "cover"


class Upload(Timing):
    display: bool = False


class Display(Timing):
    type: Literal["message", "scene", "photo", "custom"]
    scene: str | None = None
    title: str | None = None
    message: str | None = None
    subtitle: str | None = None
    accent: str | None = None
    image_id: str | None = None


class SceneEnabled(ControlModel):
    enabled: bool = Field(strict=True)


class Manual(ControlModel):
    scene: str
    refresh: bool = True


class Intervals(ControlModel):
    rotation: Literal[0, 180] | None = None
    min_refresh_interval_seconds: int | None = None
    default_refresh_interval_seconds: int | None = None


class Settings(ControlModel):
    timezone: str | None = None
    display: Intervals | None = None
    schedule: list[ScheduleEntry] | None = None

    def apply(self, config: AppConfig) -> AppConfig:
        changes = self.model_dump(exclude_unset=True)
        current = config.model_dump()
        if "display" in changes and changes["display"] is not None:
            current["display"].update(changes.pop("display"))
        try:
            return AppConfig.model_validate(current | changes)
        except ValidationError as exc:
            raise HTTPException(422, "Invalid runtime configuration") from exc


async def read_form(request: Request) -> bytes:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data;"):
        raise HTTPException(415, "Expected multipart form data")
    body = bytearray(f"Content-Type: {content_type}\r\n\r\n", "latin1")
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_IMAGE_BYTES + 65536:
            raise HTTPException(413, "Upload too large")
        body.extend(chunk)
    return bytes(body)


def _parse_form(body: bytes) -> tuple[Upload, bytes]:
    # This installation has no multipart dependency. Decode binary MIME parts
    # with the standard library, without treating uploaded names as paths.
    message = BytesParser(policy=policy.default).parsebytes(body)
    fields: dict[str, Any] = {}
    if message.defects or not message.is_multipart():
        raise ValueError
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str) or name in fields or part.is_multipart():
            raise ValueError
        value = part.get_payload(decode=True)
        if not isinstance(value, bytes):
            raise ValueError
        fields[name] = value if name == "file" else value.decode()
    content = fields.pop("file", b"")
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds 10 MiB")
    return Upload.model_validate(fields), content


def save_upload(store: StateStore, body: bytes) -> tuple[str, str, Upload]:
    try:
        options, content = _parse_form(body)
        # Accept raster decoders only. Vector formats may invoke an external tool.
        formats = ("PNG", "JPEG", "GIF", "BMP", "WEBP", "TIFF", "AVIF")
        with Image.open(BytesIO(content), formats=formats) as image:
            if image.width * image.height > 24_000_000:
                raise ValueError
            image.load()
            suffix = (image.format or "img").lower()
    except (
        OSError,
        ValueError,
        SyntaxError,
        MessageError,
        RecursionError,
        Image.DecompressionBombError,
    ) as exc:
        raise HTTPException(422, "Invalid image or upload form") from exc
    image_id = uuid4().hex
    path = store.path.parent / "uploads" / f"{image_id}.{suffix}"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        store.record_upload(image_id, path.name, path)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return image_id, path.name, options
