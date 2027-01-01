"""Tests for Gast's inference-independent bridge service."""

from fastapi.testclient import TestClient

from ultron.server import gast_bridge_oauth
from ultron.server.gast_service import app


def test_health_does_not_require_an_inference_engine():
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_reports_missing_database_configuration(monkeypatch):
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "GAST_BRIDGE_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)

    response = TestClient(app).get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert set(response.json()["missing_configuration"]) == {
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "GAST_BRIDGE_DATABASE_URL",
    }


def test_bridge_chat_returns_clear_503_without_inference(monkeypatch):
    monkeypatch.setattr(gast_bridge_oauth, "_token_record", lambda *_args: {"user_id": "test-user"})

    response = TestClient(app).post(
        "/v1/bridge/chat",
        headers={"Authorization": "Bearer test-token"},
        json={"message": "hello"},
    )

    assert response.status_code == 503
    assert "no inference provider is configured" in response.json()["detail"]
