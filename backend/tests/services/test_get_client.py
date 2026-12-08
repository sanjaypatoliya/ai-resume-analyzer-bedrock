from unittest.mock import MagicMock, patch

import pytest
from botocore.config import Config

from app.config import get_settings
from app.services.s3_service import _get_client


@pytest.fixture
def no_profile(monkeypatch):
    """Explicit-keys / env path: no profile, fake keys, default region."""
    # An empty env var overrides AWS_PROFILE from backend/.env (delenv would not).
    # boto3.client is patched in these tests, so the empty value never reaches boto.
    monkeypatch.setenv("AWS_PROFILE", "")
    # conftest injects fake keys; drop them so the default-call test sees no keys
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    get_settings.cache_clear()


@pytest.fixture
def with_profile(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "some-profile")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    get_settings.cache_clear()


class TestGetClientWithoutProfile:
    def test_defaults_use_aws_region_and_no_config(self, no_profile):
        with patch("app.services.s3_service.boto3.client") as mock_client:
            _get_client("s3")

        mock_client.assert_called_once_with("s3", region_name="us-east-1")

    def test_region_and_config_are_passed(self, no_profile):
        config = Config(read_timeout=120)
        with patch("app.services.s3_service.boto3.client") as mock_client:
            _get_client("bedrock-runtime", region="us-west-2", config=config)

        mock_client.assert_called_once_with(
            "bedrock-runtime", region_name="us-west-2", config=config
        )

    def test_keys_and_endpoint_still_passed(self, no_profile, monkeypatch):
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
        monkeypatch.setenv("AWS_ENDPOINT_URL", "http://localhost:4566")
        get_settings.cache_clear()
        config = Config(retries={"max_attempts": 3})

        with patch("app.services.s3_service.boto3.client") as mock_client:
            _get_client("s3", config=config)

        mock_client.assert_called_once_with(
            "s3",
            region_name="us-east-1",
            aws_access_key_id="key",
            aws_secret_access_key="secret",
            endpoint_url="http://localhost:4566",
            config=config,
        )


class TestGetClientWithProfile:
    def test_defaults_use_aws_region_and_no_config(self, with_profile):
        with patch("app.services.s3_service.boto3.Session") as mock_session:
            session = MagicMock()
            mock_session.return_value = session
            _get_client("s3")

        mock_session.assert_called_once_with(profile_name="some-profile", region_name="us-east-1")
        session.client.assert_called_once_with("s3")

    def test_region_and_config_are_passed(self, with_profile):
        config = Config(read_timeout=120)
        with patch("app.services.s3_service.boto3.Session") as mock_session:
            session = MagicMock()
            mock_session.return_value = session
            _get_client("bedrock-runtime", region="us-west-2", config=config)

        mock_session.assert_called_once_with(profile_name="some-profile", region_name="us-west-2")
        session.client.assert_called_once_with("bedrock-runtime", config=config)

    def test_endpoint_still_passed(self, with_profile, monkeypatch):
        monkeypatch.setenv("AWS_ENDPOINT_URL", "http://localhost:4566")
        get_settings.cache_clear()
        with patch("app.services.s3_service.boto3.Session") as mock_session:
            session = MagicMock()
            mock_session.return_value = session
            _get_client("s3")

        session.client.assert_called_once_with("s3", endpoint_url="http://localhost:4566")
