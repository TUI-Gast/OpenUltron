"""Security and protocol tests for the Gast OAuth 2.1 + PKCE bridge."""
from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ultron.server import gast_bridge_oauth as bridge


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "https://gast-auth.example.test")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "public-anon-test-key")
    app = FastAPI()
    app.include_router(bridge.create_gast_bridge_router())
    return TestClient(app)


def _register(client):
    response = client.post(
        "/oauth/register",
        json={
            "client_name": "ChatGPT test",
            "redirect_uris": ["https://chatgpt.com/aip/g-123/oauth/callback"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["client_id"]


def _begin(client, client_id, verifier="v" * 48):
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    response = client.get(
        "/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "scope": "gast:chat",
            "state": "high-entropy-state-value-123456",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
    )
    assert response.status_code == 200, response.text
    assert "Connect to Gast" in response.text
    # The transaction identifier is embedded as a JS string literal.
    marker = "const tx="
    tx = response.text.split(marker, 1)[1].split(";", 1)[0].strip()
    import json
    return json.loads(tx), verifier


def _approve(client, monkeypatch, transaction_id, approved=True):
    async def verify(_token):
        return {"id": "gast-user-42", "user_metadata": {"name": "Gast User"}}

    monkeypatch.setattr(bridge, "_verify_gast_session", verify)
    return client.post(
        "/oauth/approve",
        headers={"Authorization": "Bearer gast-session-test"},
        json={"transaction_id": transaction_id, "approved": approved},
    )


def test_metadata_and_dynamic_registration(client):
    metadata = client.get("/.well-known/oauth-authorization-server")
    assert metadata.status_code == 200
    assert "S256" in metadata.json()["code_challenge_methods_supported"]
    assert metadata.json()["token_endpoint"].endswith("/oauth/token")
    assert metadata.json()["token_endpoint_auth_methods_supported"] == ["none"]

    valid = client.post(
        "/oauth/register",
        json={"redirect_uris": ["https://chatgpt.com/aip/g-123/oauth/callback"]},
    )
    assert valid.status_code == 200
    assert valid.json()["token_endpoint_auth_method"] == "none"

    invalid = client.post(
        "/oauth/register",
        json={"redirect_uris": ["ftp://chatgpt.com/callback"]},
    )
    assert invalid.status_code == 400

def test_rejects_unregistered_redirect_and_missing_pkce(client):
    client_id = _register(client)
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": "https://attacker.example/callback",
        "state": "high-entropy-state-value-123456",
        "code_challenge": "challenge",
        "code_challenge_method": "S256",
    }
    assert client.get("/oauth/authorize", params=params).status_code == 400
    params["redirect_uri"] = "https://chatgpt.com/aip/g-123/oauth/callback"
    params.pop("code_challenge_method")
    assert client.get("/oauth/authorize", params=params).status_code == 400


def test_full_authorization_code_pkce_chat_scope_and_revocation(client, monkeypatch):
    client_id = _register(client)
    transaction_id, verifier = _begin(client, client_id)
    approved = _approve(client, monkeypatch, transaction_id)
    assert approved.status_code == 200, approved.text
    callback = urlparse(approved.json()["redirect_url"])
    query = parse_qs(callback.query)
    assert query["state"] == ["high-entropy-state-value-123456"]
    code = query["code"][0]

    wrong = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "code": code,
            "code_verifier": "wrong-verifier-value-that-is-long-enough-123",
        },
    )
    assert wrong.status_code == 400

    # A PKCE failure must not consume the code; a legitimate retry can redeem it.
    good = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "code": code,
            "code_verifier": verifier,
        },
    )
    assert good.status_code == 200, good.text
    tokens = good.json()
    assert tokens["token_type"] == "Bearer"
    assert tokens["expires_in"] > 0
    assert "gast:chat" in tokens["scope"]

    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    caps = client.get("/v1/bridge/capabilities", headers=headers)
    assert caps.status_code == 200
    assert caps.json()["account_id"] == "gast-user-42"

    replay = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "code": code,
            "code_verifier": verifier,
        },
    )
    assert replay.status_code == 400

    revoked = client.post("/oauth/revoke", data={"token": tokens["access_token"]})
    assert revoked.status_code == 200
    assert client.get("/v1/bridge/capabilities", headers=headers).status_code == 401


def test_refresh_tokens_rotate_and_scope_is_enforced(client, monkeypatch):
    client_id = _register(client)
    # Exercise scope enforcement with a real token created by the flow.
    transaction_id, verifier = _begin(client, client_id)
    approved = _approve(client, monkeypatch, transaction_id)
    code = parse_qs(urlparse(approved.json()["redirect_url"]).query)["code"][0]
    tokens = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "code": code,
            "code_verifier": verifier,
        },
    ).json()
    denied = client.get(
        "/v1/bridge/connections/current",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert denied.status_code == 403

    rotated = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["refresh_token"] != tokens["refresh_token"]
    replay = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert replay.status_code == 400


def test_account_verification_requires_valid_supabase_session(client, monkeypatch):
    async def invalid(_token):
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Invalid Gast session")

    monkeypatch.setattr(bridge, "_verify_gast_session", invalid)
    response = client.post(
        "/oauth/approve",
        headers={"Authorization": "Bearer not-a-real-session"},
        json={"transaction_id": "t" * 32, "approved": True},
    )
    assert response.status_code == 401

def test_chat_route_forwards_to_gast_engine(client, monkeypatch):
    client_id = _register(client)
    transaction_id, verifier = _begin(client, client_id)
    approved = _approve(client, monkeypatch, transaction_id)
    code = parse_qs(urlparse(approved.json()["redirect_url"]).query)["code"][0]
    tokens = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/aip/g-123/oauth/callback",
            "code": code,
            "code_verifier": verifier,
        },
    ).json()

    async def fake_chat(_body, _request):
        return {
            "id": "chatcmpl-test-123",
            "model": "gast-test-model",
            "choices": [{"message": {"content": "Hello from Gast"}}],
        }

    monkeypatch.setattr("ultron.server.routes.chat_completions", fake_chat)
    response = client.post(
        "/v1/bridge/chat",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={"message": "Hello Gast"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["message"] == "Hello from Gast"
    assert response.json()["model"] == "gast-test-model"


def test_hosted_environment_refuses_ephemeral_sqlite_storage(client, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.delenv("GAST_BRIDGE_DATABASE_URL", raising=False)
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-feature-test")
    with pytest.raises(HTTPException) as exc:
        bridge._connect()
    assert exc.value.status_code == 503
    assert "PostgreSQL storage" in exc.value.detail
