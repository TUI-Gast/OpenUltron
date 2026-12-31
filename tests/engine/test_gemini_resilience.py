"""Regression tests for Gemini temporary-failure handling."""

from __future__ import annotations

from unittest import mock

import pytest

from ultron.core.types import Message, Role
from ultron.engine._base import EngineConnectionError
from ultron.engine.cloud import CloudEngine, _is_transient_google_error


def _messages():
    return [Message(role=Role.USER, content="Hello")]


@pytest.mark.parametrize(
    "error",
    [
        Exception("503 UNAVAILABLE"),
        Exception("429 RESOURCE_EXHAUSTED"),
        Exception("temporary service unavailable"),
    ],
)
def test_detects_transient_gemini_errors(error: Exception) -> None:
    assert _is_transient_google_error(error)


def test_does_not_classify_auth_errors_as_transient() -> None:
    assert not _is_transient_google_error(Exception("401 invalid API key"))


def test_generate_retries_gemini_then_uses_configured_openai_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = CloudEngine()
    engine._openai_client = object()
    attempts = {"gemini": 0}
    delays: list[float] = []

    def fail_gemini(messages, **kwargs):
        attempts["gemini"] += 1
        raise Exception("503 UNAVAILABLE")

    def openai_fallback(messages, **kwargs):
        return {"content": "Backup answer", "model": kwargs["model"]}

    monkeypatch.setattr(engine, "_generate_google", fail_gemini)
    monkeypatch.setattr(engine, "_generate_openai", openai_fallback)
    monkeypatch.setattr("ultron.engine.cloud.time.sleep", delays.append)

    result = engine.generate(_messages(), model="gemini-2.5-flash")

    assert attempts["gemini"] == 3
    assert delays == [0.5, 1.0]
    assert result["content"] == "Backup answer"
    assert result["fallback_provider"] == "OpenAI"
    assert result["fallback_from_model"] == "gemini-2.5-flash"


def test_generate_does_not_fallback_for_non_transient_gemini_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = CloudEngine()
    engine._openai_client = object()
    fallback = mock.Mock(return_value={"content": "should not run"})

    def fail_gemini(messages, **kwargs):
        raise Exception("400 INVALID_ARGUMENT")

    monkeypatch.setattr(engine, "_generate_google", fail_gemini)
    monkeypatch.setattr(engine, "_generate_openai", fallback)

    with pytest.raises(Exception, match="400 INVALID_ARGUMENT"):
        engine.generate(_messages(), model="gemini-2.5-flash")

    fallback.assert_not_called()


def test_generate_returns_friendly_error_when_no_backup_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = CloudEngine()

    def fail_gemini(messages, **kwargs):
        raise Exception("503 UNAVAILABLE")

    monkeypatch.setattr(engine, "_generate_google", fail_gemini)
    monkeypatch.setattr("ultron.engine.cloud.time.sleep", lambda _delay: None)

    with pytest.raises(EngineConnectionError, match="temporarily busy"):
        engine.generate(_messages(), model="gemini-2.5-flash")


@pytest.mark.asyncio
async def test_stream_retries_gemini_before_yielding_and_uses_configured_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = CloudEngine()
    engine._openai_client = object()
    attempts = {"gemini": 0}
    delays: list[float] = []

    async def fail_gemini(messages, **kwargs):
        attempts["gemini"] += 1
        raise Exception("429 RESOURCE_EXHAUSTED")
        yield ""  # pragma: no cover

    async def openai_stream(messages, **kwargs):
        yield "backup"

    monkeypatch.setattr(engine, "_stream_google", fail_gemini)
    monkeypatch.setattr(engine, "_stream_openai", openai_stream)
    async def record_delay(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr("ultron.engine.cloud.asyncio.sleep", record_delay)

    tokens = [
        token
        async for token in engine.stream(
            _messages(), model="gemini-2.5-flash"
        )
    ]

    assert tokens == ["backup"]
    assert attempts["gemini"] == 3
    assert delays == [0.5, 1.0]


@pytest.mark.asyncio
async def test_stream_does_not_switch_provider_after_partial_gemini_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = CloudEngine()
    engine._openai_client = object()
    fallback = mock.AsyncMock()

    async def partial_then_fail(messages, **kwargs):
        yield "partial"
        raise Exception("503 UNAVAILABLE")

    monkeypatch.setattr(engine, "_stream_google", partial_then_fail)
    monkeypatch.setattr(engine, "_stream_openai", fallback)

    tokens = []
    with pytest.raises(Exception, match="503 UNAVAILABLE"):
        async for token in engine.stream(
            _messages(), model="gemini-2.5-flash"
        ):
            tokens.append(token)

    assert tokens == ["partial"]
    fallback.assert_not_called()
