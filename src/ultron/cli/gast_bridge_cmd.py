"""Run Gast's inference-independent account and MCP bridge service."""

from __future__ import annotations

import os

import click


@click.command("gast-bridge")
@click.option("--host", default="0.0.0.0", show_default=True, help="Bind address.")
@click.option(
    "--port",
    type=int,
    default=lambda: int(os.environ.get("PORT", "8000")),
    show_default="PORT or 8000",
    help="HTTP port.",
)
def gast_bridge(host: str, port: int) -> None:
    """Start Gast OAuth/MCP without initializing an inference engine."""
    try:
        import uvicorn
    except ImportError as exc:
        raise click.ClickException(
            "Server dependencies are missing. Install the package with the [server] extra."
        ) from exc

    uvicorn.run(
        "ultron.server.gast_service:app",
        host=host,
        port=port,
        log_level="info",
    )
