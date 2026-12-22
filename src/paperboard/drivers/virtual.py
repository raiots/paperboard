"""File-backed display for hardware-free development."""

import os
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from PIL import Image

from paperboard.contracts import DisplayMode


class VirtualDisplay:
    """Publish the last completed PNG to both disk and memory."""

    mode = DisplayMode.VIRTUAL

    def __init__(
        self,
        size: tuple[int, int] = (600, 400),
        output_path: Path = Path("data/preview.png"),
    ) -> None:
        self.size = size
        self.output_path = output_path
        self._lock = Lock()
        self._png: bytes | None = None

    def initialize(self) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

    def display(self, frame: Image.Image) -> None:
        if frame.size != self.size:
            raise ValueError(f"Expected frame size {self.size}, got {frame.size}")
        with BytesIO() as buffer:
            frame.save(buffer, format="PNG")
            png = buffer.getvalue()
        with self._lock:
            self.initialize()
            with NamedTemporaryFile(dir=self.output_path.parent, delete_on_close=False) as temp:
                temp.write(png)
                temp.close()
                os.replace(temp.name, self.output_path)
            self._png = png

    def latest_png_bytes(self) -> bytes | None:
        with self._lock:
            return self._png

    def sleep(self) -> None:
        """The virtual panel has no power state."""

    def close(self) -> None:
        """No file handles persist between writes."""
