"""Validated application configuration with YAML and environment overrides."""

from datetime import time
from pathlib import Path
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from paperboard.config_io import (
    apply_environment_overrides,
    read_dotenv_values,
    read_yaml_config,
    resolve_config_path,
)
from paperboard.contracts import DisplayMode
from paperboard.redaction import redact_public_config

MIN_WAVESHARE_REFRESH_SECONDS = 180


class ServerConfig(BaseModel):
    """HTTP server bind settings."""

    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)


class HardwarePinConfig(BaseModel):
    """Verified ROCK 3C SPI and GPIO defaults for the Waveshare panel."""

    model_config = ConfigDict(extra="forbid")

    spi_bus: int = Field(default=3, ge=0)
    spi_device: int = Field(default=0, ge=0)
    rst_chip: str = "gpiochip3"
    rst_line: int = Field(default=1, ge=0)
    power_chip: str = "gpiochip3"
    power_line: int = Field(default=3, ge=0)
    busy_chip: str = "gpiochip3"
    busy_line: int = Field(default=10, ge=0)
    dc_chip: str = "gpiochip3"
    dc_line: int = Field(default=17, ge=0)


class DisplayConfig(BaseModel):
    """Display geometry, safety limits, and hardware pin mapping."""

    model_config = ConfigDict(extra="forbid")

    mode: DisplayMode = DisplayMode.VIRTUAL
    width: int = Field(default=600, gt=0)
    height: int = Field(default=400, gt=0)
    rotation: Literal[0, 180] = 0
    preview_path: Path = Path("data/preview.png")
    min_refresh_interval_seconds: int = Field(default=180, gt=0)
    default_refresh_interval_seconds: int = Field(default=900, gt=0)
    hardware: HardwarePinConfig = Field(default_factory=HardwarePinConfig)

    @model_validator(mode="after")
    def validate_refresh_safety(self) -> Self:
        if (
            self.mode == DisplayMode.WAVESHARE
            and self.min_refresh_interval_seconds < MIN_WAVESHARE_REFRESH_SECONDS
        ):
            raise ValueError("waveshare mode requires min_refresh_interval_seconds >= 180")
        if self.default_refresh_interval_seconds < self.min_refresh_interval_seconds:
            raise ValueError("default refresh interval must be >= minimum refresh interval")
        return self


class ScheduleEntry(BaseModel):
    """A local time range optionally restricted to minutes within each hour."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1)
    scene: str = Field(min_length=1)
    start: time
    end: time
    minute_start: int | None = Field(default=None, ge=0, le=59)
    minute_end: int | None = Field(default=None, ge=1, le=60)
    priority: int = 0

    @model_validator(mode="after")
    def validate_time_range(self) -> Self:
        if self.start == self.end:
            raise ValueError("schedule start and end must differ")
        if self.minute_start is None and self.minute_end is None:
            return self
        if self.minute_start is None or self.minute_end is None:
            raise ValueError("minute_start and minute_end must be provided together")
        if self.minute_start >= self.minute_end:
            raise ValueError("minute_start must be less than minute_end")
        return self


class AppConfig(BaseModel):
    """Root application configuration."""

    model_config = ConfigDict(extra="forbid")

    server: ServerConfig = Field(default_factory=ServerConfig)
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    timezone: str = "Asia/Shanghai"
    schedule: list[ScheduleEntry] = Field(default_factory=list)
    providers: dict[str, dict[str, Any]] = Field(default_factory=dict)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown IANA timezone: {value}") from exc
        return value

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize configuration with allowlisted providers and redacted secrets."""
        return redact_public_config(self.model_dump(mode="json"))


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load YAML configuration, apply ``PAPERBOARD_*`` overrides, and validate it."""
    dotenv_values = read_dotenv_values()
    config_path = resolve_config_path(path, dotenv_values)
    raw = read_yaml_config(config_path)
    apply_environment_overrides(raw, dotenv_values)
    return AppConfig.model_validate(raw)
