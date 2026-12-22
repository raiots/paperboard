"""Console entrypoint for running the PaperBoard service."""

import uvicorn

from paperboard.app import create_app
from paperboard.config import load_config


def run() -> None:
    """Load configuration and start the uvicorn server."""
    config = load_config()
    uvicorn.run(create_app(config), host=config.server.host, port=config.server.port)


if __name__ == "__main__":
    run()
