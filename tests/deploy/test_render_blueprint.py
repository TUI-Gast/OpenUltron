"""Render Blueprint contract for the inference-independent Gast bridge."""

from pathlib import Path

import yaml

RENDER_BLUEPRINT = Path(__file__).resolve().parents[2] / "render.yaml"
RENDER_DOC = Path(__file__).resolve().parents[2] / "docs/deployment/render.md"


def _service() -> dict:
    blueprint = yaml.safe_load(RENDER_BLUEPRINT.read_text(encoding="utf-8"))
    assert set(blueprint) == {"services"}
    assert len(blueprint["services"]) == 1
    return blueprint["services"][0]


def test_render_starts_the_gast_bridge_without_inference() -> None:
    service = _service()
    env = {item["key"]: item for item in service["envVars"]}

    assert service["runtime"] == "docker"
    assert service["dockerfilePath"] == "./deploy/docker/Dockerfile"
    assert service["dockerCommand"] == (
        "gast-bridge --host 0.0.0.0 --port 10000"
    )
    assert service["healthCheckPath"] == "/health"
    assert "OPENAI_API_KEY" not in env
    assert "GEMINI_API_KEY" not in env
    assert env["GAST_BRIDGE_DATABASE_URL"] == {
        "key": "GAST_BRIDGE_DATABASE_URL",
        "sync": False,
    }
    assert env["SUPABASE_URL"] == {"key": "SUPABASE_URL", "sync": False}
    assert env["SUPABASE_ANON_KEY"] == {
        "key": "SUPABASE_ANON_KEY",
        "sync": False,
    }


def test_render_docs_explain_inference_independent_startup_and_database() -> None:
    docs = RENDER_DOC.read_text(encoding="utf-8").lower()
    assert "without initializing an ai engine" in docs
    assert "gast_bridge_database_url" in docs
    assert "external postgresql" in docs
