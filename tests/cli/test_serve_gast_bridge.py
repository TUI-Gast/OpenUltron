"""Tests for the inference-independent Gast bridge startup mode."""

from click.testing import CliRunner

from ultron.cli.serve import serve


def test_gast_bridge_mode_starts_asgi_app_without_engine_discovery(
    monkeypatch,
) -> None:
    import uvicorn

    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(
        "ultron.cli.serve.get_engine",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("inference engine discovery must be skipped")
        ),
    )

    result = CliRunner().invoke(
        serve,
        [
            "--host",
            "0.0.0.0",
            "--port",
            "10000",
            "--engine",
            "cloud",
            "--model",
            "gemini-2.5-flash",
        ],
        env={"GAST_BRIDGE_MODE": "1", "PORT": "10000"},
    )

    assert result.exit_code == 0, result.output
    assert calls == [
        (
            ("ultron.server.gast_service:app",),
            {
                "host": "0.0.0.0",
                "port": 10000,
                "log_level": "info",
            },
        )
    ]


def test_gast_bridge_mode_uses_port_environment_when_cli_port_is_omitted(
    monkeypatch,
) -> None:
    import uvicorn

    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(kwargs))

    result = CliRunner().invoke(
        serve,
        [],
        env={"GAST_BRIDGE_MODE": "true", "PORT": "12345"},
    )

    assert result.exit_code == 0, result.output
    assert calls == [{"host": "0.0.0.0", "port": 12345, "log_level": "info"}]
