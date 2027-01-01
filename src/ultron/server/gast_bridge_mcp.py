"""Gast's minimal stateless Streamable HTTP MCP endpoint for ChatGPT."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ultron.server.gast_bridge_oauth import _bearer, _resource_identifier, _token_record

logger = logging.getLogger(__name__)

_PROTOCOL_VERSIONS = {"2025-03-26", "2025-06-18", "2025-11-25"}
_SERVER_VERSION = "1.0.0"
_MAX_MCP_REQUEST_BYTES = 1_048_576


def _response_headers(request: Request, *, protocol_version: str | None = None) -> dict[str, str]:
    version = protocol_version or request.headers.get("mcp-protocol-version", "")
    headers = {"Cache-Control": "no-store"}
    if version in _PROTOCOL_VERSIONS:
        headers["Mcp-Protocol-Version"] = version
    return headers


def _rpc_error(request_id: Any, code: int, message: str, request: Request | None = None) -> JSONResponse:
    headers = _response_headers(request) if request is not None else {"Cache-Control": "no-store"}
    return JSONResponse(
        {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}},
        headers=headers,
    )


def _auth_challenge(request: Request) -> HTTPException:
    resource = _resource_identifier(request)
    metadata = resource + "/.well-known/oauth-protected-resource"
    return HTTPException(
        status_code=401,
        detail="Connect your Gast account to use Gast tools.",
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata}", scope="gast:chat"'},
    )


def _authorize_tool_call(request: Request) -> None:
    try:
        _token_record(_bearer(request), "gast:chat")
    except HTTPException as exc:
        if exc.status_code == 401:
            raise _auth_challenge(request) from exc
        raise


def _tools() -> list[dict[str, Any]]:
    return [
        {
            "name": "ask_gast",
            "title": "Ask Gast",
            "description": (
                "Send a message to the signed-in user's Gast AI account and return "
                "Gast's answer. Use this when the user explicitly wants Gast to answer "
                "or help with a task."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 20000,
                        "description": "The message to send to Gast.",
                    },
                    "conversation_id": {
                        "type": "string",
                        "maxLength": 128,
                        "description": "Optional Gast conversation identifier.",
                    },
                    "context": {
                        "type": "array",
                        "maxItems": 20,
                        "description": "Optional recent conversation messages.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "role": {"type": "string", "enum": ["user", "assistant"]},
                                "content": {"type": "string", "maxLength": 20000},
                            },
                            "required": ["role", "content"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["message"],
                "additionalProperties": False,
            },
            "annotations": {
                "title": "Ask Gast",
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": False,
                "openWorldHint": True,
            },
        }
    ]


async def _ask_gast(request: Request, arguments: dict[str, Any]) -> dict[str, Any]:
    message = arguments.get("message")
    if not isinstance(message, str) or not message.strip() or len(message) > 20000:
        raise ValueError("message must contain between 1 and 20,000 characters")

    raw_context = arguments.get("context", [])
    if not isinstance(raw_context, list) or len(raw_context) > 20:
        raise ValueError("context must be a list of at most 20 messages")

    from ultron.server.models import ChatCompletionRequest, ChatMessage
    from ultron.server.routes import chat_completions

    messages = []
    for item in raw_context:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            messages.append(ChatMessage(role=role, content=content[:20000]))
    messages.append(ChatMessage(role="user", content=message.strip()))

    body = ChatCompletionRequest(
        model=getattr(request.app.state, "model", "default"),
        messages=messages,
        stream=False,
    )
    try:
        result = await chat_completions(body, request)
        data = result.model_dump() if hasattr(result, "model_dump") else result
        answer = data["choices"][0]["message"]["content"] or ""
        request_id = data.get("id", "")
        return {
            "answer": answer,
            "conversation_id": arguments.get("conversation_id") or request_id,
            "model": data.get("model", ""),
            "request_id": request_id,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Gast MCP chat tool failed")
        raise RuntimeError("Gast could not complete the request right now.") from exc


def create_gast_mcp_router() -> APIRouter:
    """Expose a narrow, OAuth-protected MCP tool surface at POST /mcp."""
    router = APIRouter(tags=["Gast MCP"])

    @router.post("/mcp")
    async def mcp_endpoint(request: Request):
        accept = request.headers.get("accept", "")
        if accept and "*/*" not in accept and "application/json" not in accept:
            return Response(status_code=406)

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > _MAX_MCP_REQUEST_BYTES:
                    return Response(status_code=413)
            except ValueError:
                pass

        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > _MAX_MCP_REQUEST_BYTES:
                return Response(status_code=413)

        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _rpc_error(None, -32700, "Parse error", request)
        if not isinstance(payload, dict):
            return _rpc_error(None, -32600, "Invalid Request", request)

        request_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        if not isinstance(method, str) or not isinstance(params, dict):
            return _rpc_error(request_id, -32600, "Invalid Request", request)

        # JSON-RPC notifications do not receive a response body.
        if method.startswith("notifications/"):
            return Response(status_code=202)

        if method == "initialize":
            requested_version = params.get("protocolVersion")
            protocol_version = (
                requested_version
                if requested_version in _PROTOCOL_VERSIONS
                else "2025-11-25"
            )
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": protocol_version,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "gast", "version": _SERVER_VERSION},
                        "instructions": (
                            "Gast is the user's personal AI assistant. Use ask_gast "
                            "when the user asks to consult Gast."
                        ),
                    },
                },
                headers=_response_headers(request, protocol_version=protocol_version),
            )

        if method == "ping":
            return JSONResponse(
                {"jsonrpc": "2.0", "id": request_id, "result": {}},
                headers=_response_headers(request),
            )

        if method == "tools/list":
            return JSONResponse(
                {"jsonrpc": "2.0", "id": request_id, "result": {"tools": _tools()}},
                headers=_response_headers(request),
            )

        if method == "tools/call":
            _authorize_tool_call(request)
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name != "ask_gast":
                return _rpc_error(request_id, -32601, "Unknown Gast tool", request)
            if not isinstance(arguments, dict):
                return _rpc_error(request_id, -32602, "Tool arguments must be an object", request)
            try:
                result = await _ask_gast(request, arguments)
            except ValueError as exc:
                return _rpc_error(request_id, -32602, str(exc), request)
            except HTTPException as exc:
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [{"type": "text", "text": exc.detail}],
                            "isError": True,
                        },
                    },
                    headers=_response_headers(request),
                )
            except Exception:
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [
                                {"type": "text", "text": "Gast could not complete the request right now."}
                            ],
                            "isError": True,
                        },
                    },
                    headers=_response_headers(request),
                )
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": result["answer"]}],
                        "structuredContent": {
                            "conversation_id": result["conversation_id"],
                            "model": result["model"],
                            "request_id": result["request_id"],
                        },
                        "isError": False,
                    },
                },
                headers=_response_headers(request),
            )

        return _rpc_error(request_id, -32601, "Method not found", request)

    @router.get("/mcp")
    async def mcp_get_not_supported():
        return Response(
            status_code=405,
            headers={"Allow": "POST"},
        )

    @router.delete("/mcp")
    async def mcp_delete_not_supported():
        return Response(
            status_code=405,
            headers={"Allow": "POST"},
        )

    return router
