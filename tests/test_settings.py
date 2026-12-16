"""Configuration tests use isolated sources and never depend on a developer token."""

import pytest

from eke_mcp import Settings
from eke_mcp import settings as settings_module
from eke_mcp.__main__ import main


def test_file_and_process_precedence(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EKE_API_URL=https://api.test/\n"
        "EKE_MCP_TRANSPORT=streamable-http\n"
        "EKE_MCP_HOST=mcp.test\n"
        "EKE_MCP_PORT=9181\n"
        "EKE_API_TIMEOUT=8.5\n"
    )
    monkeypatch.setattr(settings_module, "ENV_FILE", env_file)
    for key in (
        "EKE_API_URL",
        "EKE_MCP_HOST",
        "EKE_MCP_TRANSPORT",
        "EKE_API_TIMEOUT",
        "EKE_MCP_PUBLIC_URL",
        "EKE_AUTH_SERVER_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("EKE_MCP_PORT", "9090")
    monkeypatch.chdir(tmp_path.parent)
    settings = Settings()
    assert settings.api_url == settings.authorization_server_url == "https://api.test"
    assert settings.resource_url == "http://mcp.test:9090"
    assert settings.api_timeout == 8.5
    assert settings.is_http


def test_explicit_url_and_mapping_do_not_inherit_credentials(monkeypatch):
    monkeypatch.setenv("EKE_API_TOKEN", "local-token")
    assert Settings(api_url="https://other.test").api_token is None
    settings = Settings.from_env({"EKE_API_URL": "https://other.test"})
    assert settings.api_token is None
    assert settings.transport == "stdio"
    assert settings.port is None


def test_container_metadata_uses_public_addresses():
    settings = Settings.from_env(
        {
            "EKE_API_URL": "http://api.test/",
            "EKE_MCP_TRANSPORT": "streamable-http",
            "EKE_MCP_HOST": "0.0.0.0",
            "EKE_MCP_PORT": "9020",
            "EKE_MCP_PUBLIC_URL": "https://mcp.example.com/",
            "EKE_AUTH_SERVER_URL": "https://eke.example.com/",
        }
    )
    assert settings.resource_url == "https://mcp.example.com"
    assert settings.authorization_server_url == "https://eke.example.com"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"EKE_API_URL": ""}, "EKE_API_URL"),
        ({"EKE_API_URL": "ftp://invalid"}, "EKE_API_URL"),
        ({"EKE_API_TIMEOUT": "nan"}, "EKE_API_TIMEOUT"),
        ({"EKE_API_TIMEOUT": "0"}, "EKE_API_TIMEOUT"),
        ({"EKE_MCP_TRANSPORT": "sse"}, "EKE_MCP_TRANSPORT"),
        ({"EKE_MCP_TRANSPORT": "streamable-http"}, "EKE_MCP_HOST"),
        ({"EKE_MCP_PORT": "wrong"}, "EKE_MCP_PORT"),
        ({"EKE_MCP_PORT": "65536"}, "EKE_MCP_PORT"),
        ({"EKE_MCP_PORT": "0"}, "EKE_MCP_PORT"),
        (
            {"EKE_MCP_HOST": "::", "EKE_MCP_PORT": "9141", "EKE_MCP_TRANSPORT": "streamable-http"},
            "EKE_MCP_PUBLIC_URL",
        ),
    ],
)
def test_invalid_settings_report_the_variable(overrides, message):
    with pytest.raises(ValueError, match=message):
        Settings.from_env({"EKE_API_URL": "https://api.test", **overrides})


def test_entry_point_reports_missing_api_url_and_stdio_token(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings_module, "ENV_FILE", tmp_path / "missing.env")
    for key in ("EKE_API_URL", "EKE_API_TOKEN", "EKE_MCP_PORT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("EKE_MCP_TRANSPORT", "stdio")
    assert main() == 2
    assert "EKE_API_URL" in capsys.readouterr().err
    monkeypatch.setenv("EKE_API_URL", "https://api.test")
    assert main() == 2
    assert "EKE_API_TOKEN" in capsys.readouterr().err
