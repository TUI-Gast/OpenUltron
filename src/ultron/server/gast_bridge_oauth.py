"""Gast account OAuth 2.1 + PKCE bridge for authorized ChatGPT connections.

Public clients use Authorization Code + PKCE (S256). Gast account identity is
verified against the configured Supabase Auth project; access and refresh
tokens are opaque, hashed at rest, scoped, expiring, and revocable.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

_ALLOWED_SCOPES = {"gast:chat", "gast:account:read"}
_ACCESS_TTL = 3600
_REFRESH_TTL = 60 * 60 * 24 * 30
_CODE_TTL = 300


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _b64url(data: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _db_path() -> Path:
    home = Path(os.environ.get("OPENJARVIS_HOME", Path.home() / ".openjarvis"))
    home.mkdir(parents=True, exist_ok=True)
    return home / "gast-oauth.sqlite3"


def _resource_identifier(request: Request) -> str:
    """Return the canonical OAuth resource identifier shared by MCP and OAuth."""
    configured = os.environ.get("GAST_MCP_RESOURCE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    return str(request.base_url).rstrip("/")


class _ConnectionAdapter:
    """Small SQLite/Postgres compatibility layer for the bridge token store."""

    def __init__(self, connection: Any, *, postgres: bool) -> None:
        self.connection = connection
        self.postgres = postgres

    def execute(self, statement: str, params: tuple = ()):
        if self.postgres:
            if statement == "BEGIN IMMEDIATE":
                statement = "BEGIN"
            statement = statement.replace("?", "%s")
            if (
                statement.startswith("SELECT * FROM oauth_requests")
                or statement.startswith("SELECT * FROM oauth_codes")
                or "FROM oauth_tokens WHERE token_hash=%s AND token_type='refresh'" in statement
            ):
                statement += " FOR UPDATE"
        return self.connection.execute(statement, params)

    def commit(self) -> None:
        self.connection.commit()

    def rollback(self) -> None:
        self.connection.rollback()

    def close(self) -> None:
        self.connection.close()


def _connect() -> _ConnectionAdapter:
    database_url = os.environ.get("GAST_BRIDGE_DATABASE_URL", "").strip()
    if not database_url and (
        os.environ.get("RENDER_SERVICE_ID") or os.environ.get("RENDER_INSTANCE_ID")
    ):
        raise HTTPException(
            status_code=503,
            detail="Durable Gast OAuth PostgreSQL storage is required on hosted deployments.",
        )
    if database_url:
        if not database_url.startswith(("postgres://", "postgresql://")):
            raise RuntimeError("GAST_BRIDGE_DATABASE_URL must be a PostgreSQL connection URL.")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL bridge storage requires the server extra with psycopg.") from exc
        connection = psycopg.connect(database_url, row_factory=dict_row, connect_timeout=8, sslmode="require")
        connection.execute("SET search_path TO gast_bridge")
        statements = (
            """CREATE TABLE IF NOT EXISTS oauth_clients (
                client_id TEXT PRIMARY KEY, client_name TEXT NOT NULL,
                redirect_uris TEXT NOT NULL, created_at BIGINT NOT NULL)""",
            """CREATE TABLE IF NOT EXISTS oauth_requests (
                transaction_id TEXT PRIMARY KEY, client_id TEXT NOT NULL,
                redirect_uri TEXT NOT NULL, scope TEXT NOT NULL, state TEXT NOT NULL,
                code_challenge TEXT NOT NULL, created_at BIGINT NOT NULL)""",
            """CREATE TABLE IF NOT EXISTS oauth_codes (
                code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, user_id TEXT NOT NULL,
                redirect_uri TEXT NOT NULL, scope TEXT NOT NULL, code_challenge TEXT NOT NULL,
                expires_at BIGINT NOT NULL, consumed INTEGER NOT NULL DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS oauth_tokens (
                token_hash TEXT PRIMARY KEY, token_type TEXT NOT NULL, client_id TEXT NOT NULL,
                user_id TEXT NOT NULL, scope TEXT NOT NULL, expires_at BIGINT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0, parent_hash TEXT)""",
        )
        for statement in statements:
            connection.execute(statement)
        connection.commit()
        return _ConnectionAdapter(connection, postgres=True)

    home = Path(os.environ.get("OPENJARVIS_HOME", Path.home() / ".openjarvis"))
    home.mkdir(parents=True, exist_ok=True)
    path = home / "gast-oauth.sqlite3"
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS oauth_clients (
            client_id TEXT PRIMARY KEY, client_name TEXT NOT NULL,
            redirect_uris TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS oauth_requests (
            transaction_id TEXT PRIMARY KEY, client_id TEXT NOT NULL,
            redirect_uri TEXT NOT NULL, scope TEXT NOT NULL, state TEXT NOT NULL,
            code_challenge TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS oauth_codes (
            code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, user_id TEXT NOT NULL,
            redirect_uri TEXT NOT NULL, scope TEXT NOT NULL, code_challenge TEXT NOT NULL,
            expires_at INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS oauth_tokens (
            token_hash TEXT PRIMARY KEY, token_type TEXT NOT NULL, client_id TEXT NOT NULL,
            user_id TEXT NOT NULL, scope TEXT NOT NULL, expires_at INTEGER NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0, parent_hash TEXT
        );
        """
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return _ConnectionAdapter(db, postgres=False)


@contextmanager
def _database():
    """Open one short-lived SQLite transaction and always close its handle."""
    db = _connect()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _supabase_settings() -> tuple[str, str]:
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    anon = os.environ.get("SUPABASE_ANON_KEY", "")
    if not url or not anon:
        raise HTTPException(
            status_code=503,
            detail="Gast account sign-in is not configured on this environment.",
        )
    return url, anon


async def _verify_gast_session(access_token: str) -> dict[str, Any]:
    """Ask the configured Gast Supabase Auth project to validate the session."""
    url, anon = _supabase_settings()
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"{url}/auth/v1/user",
                headers={"apikey": anon, "Authorization": f"Bearer {access_token}"},
            )
        if response.status_code != 200:
            raise HTTPException(status_code=401, detail="Gast account session is invalid or expired.")
        user = response.json()
        if not isinstance(user, dict) or not user.get("id"):
            raise HTTPException(status_code=401, detail="Gast account identity could not be verified.")
        return user
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        logger.warning("Gast Auth verification unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Gast account verification is temporarily unavailable.") from exc


def _bearer(request: Request) -> str:
    value = request.headers.get("authorization", "")
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    return token


def _token_record(token: str, required_scope: str | None = None) -> sqlite3.Row:
    now = int(time.time())
    with _database() as db:
        row = db.execute(
            "SELECT * FROM oauth_tokens WHERE token_hash=? AND token_type='access'",
            (_digest(token),),
        ).fetchone()
    if row is None or row["revoked"] or row["expires_at"] <= now:
        raise HTTPException(status_code=401, detail="Access token is invalid, expired, or revoked.", headers={"WWW-Authenticate": "Bearer"})
    scopes = set(row["scope"].split())
    if required_scope and required_scope not in scopes:
        raise HTTPException(status_code=403, detail=f"Missing required scope: {required_scope}")
    return row


class RegistrationRequest(BaseModel):
    redirect_uris: list[str] = Field(min_length=1, max_length=10)
    client_name: str = Field(default="ChatGPT", min_length=1, max_length=100)
    token_endpoint_auth_method: str = "none"
    grant_types: list[str] = Field(default_factory=lambda: ["authorization_code", "refresh_token"])
    response_types: list[str] = Field(default_factory=lambda: ["code"])


class ApprovalRequest(BaseModel):
    transaction_id: str = Field(min_length=20, max_length=100)
    approved: bool


class BridgeChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = Field(default=None, max_length=128)
    context: list[dict[str, str]] = Field(default_factory=list, max_length=20)


def _valid_redirect(uri: str) -> bool:
    from urllib.parse import urlparse
    parsed = urlparse(uri)
    if parsed.scheme == "https" and parsed.hostname:
        return True
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}


def _consent_html(transaction_id: str, client_name: str, scopes: list[str]) -> tuple[str, str, str]:
    supabase_url, anon = _supabase_settings()
    safe_name = html.escape(client_name)
    scope_list = "".join(f"<li>{html.escape(s)}</li>" for s in scopes)
    config = json.dumps({"url": supabase_url, "anon": anon}).replace("<", "\\u003c")
    tx = json.dumps(transaction_id)
    nonce = secrets.token_urlsafe(18)
    from urllib.parse import urlparse
    parsed_supabase = urlparse(supabase_url)
    supabase_origin = f"{parsed_supabase.scheme}://{parsed_supabase.netloc}"
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connect ChatGPT to Gast</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1020;color:#eef2ff;font:16px system-ui}}
main{{width:min(440px,calc(100% - 40px));padding:30px;border:1px solid #29334d;border-radius:20px;background:#121a2d;box-sizing:border-box}}
h1{{margin-top:0}}p,li{{color:#c1cbe0;line-height:1.55}}input,button{{width:100%;box-sizing:border-box;padding:12px;margin:7px 0;border-radius:9px;border:1px solid #465574;background:#0b1020;color:white}}
button{{background:#5267e8;border:0;font-weight:700;cursor:pointer}}button.secondary{{background:#26334e}}#status{{min-height:24px;color:#ffcf80}}
</style></head><body><main><h1>Connect to Gast</h1>
<p><b>{safe_name}</b> is requesting access to your Gast account.</p>
<p>Requested permissions:</p><ul>{scope_list}</ul>
<section id="login"><p>Sign in with your Gast account to continue.</p>
<input id="email" type="email" autocomplete="username" placeholder="Gast account email">
<input id="password" type="password" autocomplete="current-password" placeholder="Password">
<button id="signin">Sign in securely</button></section>
<section id="consent" hidden><p>Your Gast account is signed in. Review the permissions above before approving.</p>
<button id="approve">Approve connection</button><button class="secondary" id="deny">Cancel</button></section>
<p id="status" role="status"></p></main>
<script type="module" nonce="{nonce}">
import {{ createClient }} from "https://esm.sh/@supabase/supabase-js@2";
const cfg={config}; const tx={tx}; const supabase=createClient(cfg.url,cfg.anon);
const status=document.getElementById("status");
let session=null;
async function showSession(){{const result=await supabase.auth.getSession();session=result.data.session;if(session){{document.getElementById("login").hidden=true;document.getElementById("consent").hidden=false;}}}}
document.getElementById("signin").onclick=async()=>{{status.textContent="Signing in…";const {{data,error}}=await supabase.auth.signInWithPassword({{email:document.getElementById("email").value,password:document.getElementById("password").value}});if(error){{status.textContent=error.message;return;}}session=data.session;document.getElementById("login").hidden=true;document.getElementById("consent").hidden=false;status.textContent="";}};
async function finish(approved){{if(!session){{status.textContent="Please sign in first.";return;}}status.textContent="Processing…";const response=await fetch("/oauth/approve",{{method:"POST",headers:{{"Content-Type":"application/json","Authorization":"Bearer "+session.access_token}},body:JSON.stringify({{transaction_id:tx,approved}})}});const body=await response.json();if(!response.ok){{status.textContent=body.detail||"Could not complete authorization.";return;}}window.location.assign(body.redirect_url);}}
document.getElementById("approve").onclick=()=>finish(true);document.getElementById("deny").onclick=()=>finish(false);showSession();
</script></body></html>"""
    return page, nonce, supabase_origin


def create_gast_bridge_router() -> APIRouter:
    router = APIRouter(tags=["Gast ChatGPT Bridge"])

    @router.post("/oauth/register")
    async def register_client(payload: RegistrationRequest):
        if payload.token_endpoint_auth_method != "none":
            raise HTTPException(status_code=400, detail="Only public clients using PKCE are supported.")
        if payload.grant_types != ["authorization_code", "refresh_token"] or payload.response_types != ["code"]:
            raise HTTPException(status_code=400, detail="Unsupported OAuth grant or response type.")
        if any(not _valid_redirect(uri) for uri in payload.redirect_uris):
            raise HTTPException(status_code=400, detail="Redirect URIs must use HTTPS or localhost HTTP.")
        client_id = "gast_client_" + secrets.token_urlsafe(24)
        with _database() as db:
            db.execute(
                "INSERT INTO oauth_clients(client_id,client_name,redirect_uris,created_at) VALUES(?,?,?,?)",
                (client_id, payload.client_name, json.dumps(payload.redirect_uris), int(time.time())),
            )
        return {
            "client_id": client_id,
            "client_name": payload.client_name,
            "redirect_uris": payload.redirect_uris,
            "token_endpoint_auth_method": "none",
            "grant_types": payload.grant_types,
            "response_types": payload.response_types,
        }

    @router.get("/oauth/authorize", response_class=HTMLResponse)
    async def authorize(
        request: Request,
        response_type: str,
        client_id: str,
        redirect_uri: str,
        resource: str,
        scope: str = "gast:chat",
        state: str = "",
        code_challenge: str = "",
        code_challenge_method: str = "S256",
    ):
        import re
        if resource.rstrip("/") != _resource_identifier(request):
            raise HTTPException(status_code=400, detail="OAuth resource does not match this Gast MCP server.")
        if (
            response_type != "code"
            or code_challenge_method != "S256"
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code_challenge)
        ):
            raise HTTPException(status_code=400, detail="Authorization Code with PKCE S256 is required.")
        if len(state) < 16 or len(state) > 512:
            raise HTTPException(status_code=400, detail="A high-entropy OAuth state value is required.")
        requested = sorted(set(scope.split()))
        if not requested or not set(requested).issubset(_ALLOWED_SCOPES):
            raise HTTPException(status_code=400, detail="One or more requested scopes are not supported.")
        with _database() as db:
            client = db.execute("SELECT * FROM oauth_clients WHERE client_id=?", (client_id,)).fetchone()
            if client is None or redirect_uri not in json.loads(client["redirect_uris"]):
                raise HTTPException(status_code=400, detail="Unknown client or unregistered redirect URI.")
            transaction_id = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO oauth_requests VALUES(?,?,?,?,?,?,?)",
                (transaction_id, client_id, redirect_uri, " ".join(requested), state, code_challenge, int(time.time())),
            )
        page, nonce, supabase_origin = _consent_html(transaction_id, client["client_name"], requested)
        csp = (
            "default-src 'none'; "
            f"script-src 'self' 'nonce-{nonce}' https://esm.sh; "
            f"connect-src 'self' {html.escape(supabase_origin)}; "
            "style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        return HTMLResponse(page, headers={"Cache-Control": "no-store", "Content-Security-Policy": csp})

    @router.post("/oauth/approve")
    async def approve(payload: ApprovalRequest, request: Request):
        user = await _verify_gast_session(_bearer(request))
        with _database() as db:
            db.execute("BEGIN IMMEDIATE")
            tx = db.execute("SELECT * FROM oauth_requests WHERE transaction_id=?", (payload.transaction_id,)).fetchone()
            if tx is None or int(tx["created_at"]) < int(time.time()) - 600:
                raise HTTPException(status_code=400, detail="Authorization request expired. Start again.")
            db.execute("DELETE FROM oauth_requests WHERE transaction_id=?", (payload.transaction_id,))
            if not payload.approved:
                redirect = tx["redirect_uri"] + ("&" if "?" in tx["redirect_uri"] else "?") + urlencode({"error": "access_denied", "state": tx["state"]})
                return {"redirect_url": redirect}
            code = secrets.token_urlsafe(40)
            db.execute(
                "INSERT INTO oauth_codes(code_hash,client_id,user_id,redirect_uri,scope,code_challenge,expires_at) VALUES(?,?,?,?,?,?,?)",
                (_digest(code), tx["client_id"], str(user["id"]), tx["redirect_uri"], tx["scope"], tx["code_challenge"], int(time.time()) + _CODE_TTL),
            )
        redirect = tx["redirect_uri"] + ("&" if "?" in tx["redirect_uri"] else "?") + urlencode({"code": code, "state": tx["state"]})
        return {"redirect_url": redirect}

    @router.post("/oauth/token")
    async def token(request: Request):
        raw = (await request.body()).decode("utf-8")
        from urllib.parse import parse_qs
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        if not form:
            try:
                form = await request.json()
            except Exception:
                form = {}
        grant = form.get("grant_type")
        client_id = form.get("client_id", "")
        resource = form.get("resource", "").rstrip("/")
        if resource != _resource_identifier(request):
            raise HTTPException(status_code=400, detail="OAuth resource is missing or does not match this Gast MCP server.")
        if grant == "authorization_code":
            code = form.get("code", "")
            verifier = form.get("code_verifier", "")
            redirect_uri = form.get("redirect_uri", "")
            import re
            if not code or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
                raise HTTPException(status_code=400, detail="Invalid authorization code or PKCE verifier.")
            challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
            with _database() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM oauth_codes WHERE code_hash=?", (_digest(code),)).fetchone()
                if row is None or row["consumed"] or row["expires_at"] <= int(time.time()):
                    raise HTTPException(status_code=400, detail="Authorization code is invalid, expired, or already used.")
                if row["client_id"] != client_id or row["redirect_uri"] != redirect_uri or not secrets.compare_digest(row["code_challenge"], challenge):
                    raise HTTPException(status_code=400, detail="OAuth client, redirect URI, or PKCE verification failed.")
                db.execute("UPDATE oauth_codes SET consumed=1 WHERE code_hash=?", (_digest(code),))
                refresh = secrets.token_urlsafe(48)
                family_hash = _digest(refresh)
                access = secrets.token_urlsafe(40)
                now = int(time.time())
                db.execute(
                    "INSERT INTO oauth_tokens VALUES(?,?,?,?,?,?,0,?)",
                    (_digest(access), "access", client_id, row["user_id"], row["scope"], now + _ACCESS_TTL, family_hash),
                )
                db.execute(
                    "INSERT INTO oauth_tokens VALUES(?,?,?,?,?,?,0,?)",
                    (family_hash, "refresh", client_id, row["user_id"], row["scope"], now + _REFRESH_TTL, family_hash),
                )
                scope_value = row["scope"]
            return JSONResponse(
                {"access_token": access, "token_type": "Bearer", "expires_in": _ACCESS_TTL, "refresh_token": refresh, "scope": scope_value, "resource": resource},
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )
        if grant == "refresh_token":
            refresh = form.get("refresh_token", "")
            replay_detected = False
            response_payload = None
            with _database() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM oauth_tokens WHERE token_hash=? AND token_type='refresh'", (_digest(refresh),)).fetchone()
                if row is None or row["expires_at"] <= int(time.time()) or row["client_id"] != client_id:
                    raise HTTPException(status_code=400, detail="Refresh token is invalid, expired, or revoked.")
                family_hash = row["parent_hash"] or row["token_hash"]
                if row["revoked"]:
                    # Commit family revocation before returning the reuse error.
                    db.execute(
                        "UPDATE oauth_tokens SET revoked=1 WHERE token_hash=? OR parent_hash=?",
                        (family_hash, family_hash),
                    )
                    replay_detected = True
                else:
                    db.execute("UPDATE oauth_tokens SET revoked=1 WHERE token_hash=?", (_digest(refresh),))
                    access = secrets.token_urlsafe(40)
                    new_refresh = secrets.token_urlsafe(48)
                    now = int(time.time())
                    db.execute(
                        "INSERT INTO oauth_tokens VALUES(?,?,?,?,?,?,0,?)",
                        (_digest(access), "access", client_id, row["user_id"], row["scope"], now + _ACCESS_TTL, family_hash),
                    )
                    db.execute(
                        "INSERT INTO oauth_tokens VALUES(?,?,?,?,?,?,0,?)",
                        (_digest(new_refresh), "refresh", client_id, row["user_id"], row["scope"], now + _REFRESH_TTL, family_hash),
                    )
                    response_payload = {
                        "access_token": access,
                        "token_type": "Bearer",
                        "expires_in": _ACCESS_TTL,
                        "refresh_token": new_refresh,
                        "scope": row["scope"],
                        "resource": resource,
                    }
            if replay_detected:
                raise HTTPException(status_code=400, detail="Refresh token reuse detected; authorization was revoked.")
            return JSONResponse(
                response_payload,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )
        raise HTTPException(status_code=400, detail="Unsupported grant_type.")

    @router.post("/oauth/revoke")
    async def revoke(request: Request):
        raw = (await request.body()).decode("utf-8")
        from urllib.parse import parse_qs
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        token_value = form.get("token", "")
        if token_value:
            token_hash = _digest(token_value)
            with _database() as db:
                row = db.execute(
                    "SELECT token_hash, parent_hash FROM oauth_tokens WHERE token_hash=?",
                    (token_hash,),
                ).fetchone()
                if row is not None:
                    family_hash = row["parent_hash"] or row["token_hash"]
                    db.execute(
                        "UPDATE oauth_tokens SET revoked=1 WHERE token_hash=? OR parent_hash=?",
                        (family_hash, family_hash),
                    )
        return JSONResponse({}, headers={"Cache-Control": "no-store"})

    @router.get("/.well-known/oauth-authorization-server")
    async def authorization_metadata(request: Request):
        base = _resource_identifier(request)
        return {
            "issuer": base,
            "authorization_endpoint": base + "/oauth/authorize",
            "token_endpoint": base + "/oauth/token",
            "registration_endpoint": base + "/oauth/register",
            "revocation_endpoint": base + "/oauth/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": sorted(_ALLOWED_SCOPES),
        }

    @router.get("/.well-known/oauth-protected-resource")
    async def protected_resource_metadata(request: Request):
        base = _resource_identifier(request)
        return {
            "resource": base,
            "authorization_servers": [base],
            "scopes_supported": sorted(_ALLOWED_SCOPES),
            "bearer_methods_supported": ["header"],
        }

    @router.get("/v1/bridge/capabilities")
    async def capabilities(request: Request):
        record = _token_record(_bearer(request), "gast:chat")
        return {"service": "Gast", "capabilities": [{"id": "chat", "description": "Send messages to Gast and receive answers.", "required_scope": "gast:chat"}], "account_id": record["user_id"]}

    @router.post("/v1/bridge/chat")
    async def chat(payload: BridgeChatRequest, request: Request):
        _token_record(_bearer(request), "gast:chat")
        from ultron.server.models import ChatCompletionRequest, ChatMessage
        from ultron.server.routes import chat_completions
        messages = [ChatMessage(role=item.get("role", "user"), content=item.get("content", "")) for item in payload.context]
        messages.append(ChatMessage(role="user", content=payload.message))
        body = ChatCompletionRequest(model=getattr(request.app.state, "model", "default"), messages=messages, stream=False)
        try:
            result = await chat_completions(body, request)
            data = result.model_dump() if hasattr(result, "model_dump") else result
            answer = data["choices"][0]["message"]["content"]
            return {"conversation_id": payload.conversation_id or data.get("id", ""), "message": answer or "", "model": data.get("model", ""), "request_id": data.get("id", "")}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Gast bridge chat request failed")
            raise HTTPException(status_code=503, detail="Gast could not complete the request right now.") from exc

    @router.get("/v1/bridge/connections/current")
    async def current_connection(request: Request):
        record = _token_record(_bearer(request), "gast:account:read")
        return {"account_id": record["user_id"], "display_name": None, "scopes": record["scope"].split(), "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record["expires_at"]))}

    from ultron.server.gast_bridge_mcp import create_gast_mcp_router
    router.include_router(create_gast_mcp_router())

    return router
