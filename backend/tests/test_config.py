import pytest

from app.config import Settings

BEDROCK_ENV_VARS = [
    "BEDROCK_MODEL_ID",
    "BEDROCK_REGION",
    "BEDROCK_MAX_TOKENS",
    "BEDROCK_TEMPERATURE",
    "BEDROCK_READ_TIMEOUT",
    "BEDROCK_MAX_ATTEMPTS",
    "BEDROCK_USE_TOOL",
]


@pytest.fixture
def clean_bedrock_env(monkeypatch):
    for name in BEDROCK_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


class TestBedrockSettings:
    def test_defaults(self, clean_bedrock_env):
        settings = Settings(_env_file=None)

        assert settings.bedrock_model_id == "us.anthropic.claude-sonnet-4-6"
        assert settings.bedrock_region == "us-east-1"
        assert settings.bedrock_max_tokens == 2000
        assert settings.bedrock_temperature == 0.1
        assert settings.bedrock_read_timeout == 120
        assert settings.bedrock_max_attempts == 3
        assert settings.bedrock_use_tool is True

    def test_default_model_is_an_inference_profile(self, clean_bedrock_env):
        # The bare model ID does not work with Converse
        assert Settings(_env_file=None).bedrock_model_id.startswith("us.")

    def test_env_overrides(self, clean_bedrock_env, monkeypatch):
        monkeypatch.setenv("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-4-5")
        monkeypatch.setenv("BEDROCK_MAX_TOKENS", "500")
        monkeypatch.setenv("BEDROCK_TEMPERATURE", "0.5")
        monkeypatch.setenv("BEDROCK_USE_TOOL", "false")

        settings = Settings(_env_file=None)

        assert settings.bedrock_model_id == "us.anthropic.claude-haiku-4-5"
        assert settings.bedrock_max_tokens == 500
        assert settings.bedrock_temperature == 0.5
        assert settings.bedrock_use_tool is False
