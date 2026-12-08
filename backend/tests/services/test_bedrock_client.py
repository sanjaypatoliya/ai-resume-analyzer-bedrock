from unittest.mock import MagicMock, patch

import pytest

from app.config import get_settings
from app.services.bedrock_service import _bedrock_client


@pytest.fixture
def bedrock_env(monkeypatch):
    monkeypatch.setenv("BEDROCK_REGION", "us-east-1")
    monkeypatch.setenv("BEDROCK_READ_TIMEOUT", "120")
    monkeypatch.setenv("BEDROCK_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()


def _call():
    """Run _bedrock_client with _get_client patched; return (client, args, kwargs)."""
    with patch("app.services.bedrock_service._get_client") as mock_get_client:
        mock_get_client.return_value = MagicMock()
        client = _bedrock_client()
    args, kwargs = mock_get_client.call_args
    return client, mock_get_client, args, kwargs


class TestBedrockClient:
    def test_uses_bedrock_runtime_service(self, bedrock_env):
        _, mock_get_client, args, _ = _call()

        mock_get_client.assert_called_once()
        assert args == ("bedrock-runtime",)

    def test_returns_the_client_from_get_client(self, bedrock_env):
        client, mock_get_client, _, _ = _call()

        assert client is mock_get_client.return_value

    def test_uses_bedrock_region(self, bedrock_env):
        _, _, _, kwargs = _call()

        assert kwargs["region"] == "us-east-1"

    def test_config_has_timeout_and_retries_from_settings(self, bedrock_env):
        _, _, _, kwargs = _call()
        config = kwargs["config"]

        assert config.read_timeout == 120
        assert config.retries == {"max_attempts": 3, "mode": "standard"}

    def test_picks_up_changed_settings(self, bedrock_env, monkeypatch):
        monkeypatch.setenv("BEDROCK_REGION", "us-west-2")
        monkeypatch.setenv("BEDROCK_READ_TIMEOUT", "30")
        monkeypatch.setenv("BEDROCK_MAX_ATTEMPTS", "5")
        get_settings.cache_clear()

        _, _, _, kwargs = _call()

        assert kwargs["region"] == "us-west-2"
        assert kwargs["config"].read_timeout == 30
        assert kwargs["config"].retries["max_attempts"] == 5
