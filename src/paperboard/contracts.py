"""Core extension contracts for providers, scenes, and display drivers."""

from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field


class DisplayMode(StrEnum):
    """Supported display output modes."""

    VIRTUAL = "virtual"
    WAVESHARE = "waveshare"


class ProviderStatus(BaseModel):
    """Public health snapshot for a data provider."""

    model_config = ConfigDict(frozen=True)

    name: str
    ok: bool
    message: str = ""
    updated_at: datetime | None = None


class ContentRequest(BaseModel):
    """A narrow request object passed across provider and display boundaries."""

    model_config = ConfigDict(frozen=True)

    scene: str | None = None
    priority: int = 0
    ttl_seconds: int | None = Field(default=None, gt=0)
    payload: dict[str, Any] = Field(default_factory=dict)


class DisplayDriver(Protocol):
    """Lifecycle and frame-output boundary implemented by display backends."""

    @property
    def mode(self) -> DisplayMode:
        """Return the driver's output mode."""
        ...

    @property
    def size(self) -> tuple[int, int]:
        """Return the logical frame size as ``(width, height)``."""
        ...

    def initialize(self) -> None:
        """Open device resources explicitly; never at module import time."""
        ...

    def display(self, frame: Image.Image) -> None:
        """Output one already rendered frame."""
        ...

    def sleep(self) -> None:
        """Put the output device into its low-power state."""
        ...

    def close(self) -> None:
        """Release device resources; must be safe to call more than once."""
        ...


class DataProvider(Protocol):
    """Boundary for modules that normalize external data."""

    @property
    def name(self) -> str:
        """Return the unique provider registry name."""
        ...

    async def fetch(self, request: ContentRequest) -> Mapping[str, Any]:
        """Fetch data without rendering or touching display hardware."""
        ...

    async def health(self) -> ProviderStatus:
        """Return the provider's most recent health snapshot."""
        ...


class Scene(Protocol):
    """Boundary for modules that render provider data into a frame."""

    @property
    def name(self) -> str:
        """Return the unique scene registry name."""
        ...

    @property
    def required_providers(self) -> tuple[str, ...]:
        """Return provider names required for the ideal rendering path."""
        ...

    def render(self, data: Mapping[str, Any], size: tuple[int, int]) -> Image.Image:
        """Render injected data into a Pillow image of the requested size."""
        ...
