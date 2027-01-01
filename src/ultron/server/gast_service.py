"""Inference-independent Gast OAuth/MCP service entrypoint.

This small ASGI app keeps account linking, OAuth, and the MCP handshake online
without requiring a machine-local or cloud inference engine. Chat requests
return a clear 503 until an inference provider is configured.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ultron.server.gast_bridge_oauth import _database, create_gast_bridge_router

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Gast Cloud Bridge",
    description="Gast account authentication and ChatGPT connector gateway",
    version="1.0.0",
)

# The bridge service deliberately does not instantiate an inference engine.
# The main Ultron server remains responsible for model execution when enabled.
app.state.engine = None
app.state.model = ""
app.state.agent = None
app.state.engine_name = "unconfigured"
app.include_router(create_gast_bridge_router())


@app.middleware("http")
async def return_service_unavailable_for_chat(request: Request, call_next):
    """Keep connector setup available while clearly gating inference calls."""
    if request.url.path == "/v1/bridge/chat":
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Gast account and connector services are online, but no "
                    "inference provider is configured for this backend."
                )
            },
        )
    return await call_next(request)


@app.get("/")
async def service_info():
    return {
        "service": "Gast Cloud Bridge",
        "status": "online",
        "inference": "not_configured",
    }


@app.get("/health")
async def health():
    """Render process health; intentionally independent of database/provider."""
    return {"status": "ok", "service": "gast-cloud-bridge"}


@app.get("/ready")
async def readiness():
    """Check the configuration and live PostgreSQL connection."""
    required = ("SUPABASE_URL", "SUPABASE_ANON_KEY", "GAST_BRIDGE_DATABASE_URL")
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "missing_configuration": missing},
        )

    try:
        with _database() as db:
            row = db.execute("SELECT 1 AS connected").fetchone()
            if row is None or row["connected"] != 1:
                raise RuntimeError("PostgreSQL readiness query returned no result")
    except Exception as exc:
        logger.warning("Gast PostgreSQL readiness check failed: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable"},
        )

    return {
        "status": "ready",
        "database": "connected",
        "authentication": "configured",
    }
