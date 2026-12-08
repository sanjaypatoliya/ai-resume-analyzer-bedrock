import json
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.services.bedrock_service import analyze_resume

VALID_RESPONSE = {
    "overall_score": 72,
    "categories": [
        {"name": "Skills Match", "score": 80, "rationale": "Good match"},
        {"name": "Experience Level", "score": 70, "rationale": "Meets requirements"},
        {"name": "Education", "score": 90, "rationale": "Relevant degree"},
        {"name": "Keywords", "score": 60, "rationale": "Some missing"},
        {"name": "ATS Formatting", "score": 75, "rationale": "Clean format"},
    ],
    "skills": ["Python", "FastAPI", "AWS"],
    "experience": [{"title": "Developer", "company": "Acme", "duration": "2021-2024"}],
    "education": [{"degree": "BS CS", "institution": "University", "year": "2018"}],
    "suggestions": ["Add more keywords", "Quantify achievements"],
}


def converse_response(text: str) -> dict:
    """A Converse response carrying a single text block."""
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
    }


def tool_response(tool_input: dict, name: str = "submit_analysis") -> dict:
    """A Converse response where the model called the tool."""
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"toolUse": {"toolUseId": "tooluse_1", "name": name, "input": tool_input}}],
            }
        },
        "stopReason": "tool_use",
    }


@pytest.fixture
def client():
    """Stub the bedrock-runtime client returned by _bedrock_client."""
    with patch("app.services.bedrock_service._bedrock_client") as mock_factory:
        mock_client = MagicMock()
        mock_factory.return_value = mock_client
        yield mock_client


class TestAnalyzeResume:
    def test_returns_parsed_result(self, client):
        client.converse.return_value = converse_response(json.dumps(VALID_RESPONSE))

        result = analyze_resume("Resume text here", "Job description here")

        assert result["overall_score"] == 72
        assert "Python" in result["skills"]

    def test_strips_markdown_fences(self, client):
        wrapped = f"```json\n{json.dumps(VALID_RESPONSE)}\n```"
        client.converse.return_value = converse_response(wrapped)

        result = analyze_resume("Resume text", "Job description")

        assert result["overall_score"] == 72

    def test_raises_on_invalid_json(self, client):
        client.converse.return_value = converse_response("not valid json at all")

        with pytest.raises(RuntimeError, match="Failed to parse AI response"):
            analyze_resume("Resume text", "Job description")

    def test_raises_on_unexpected_response_shape(self, client):
        client.converse.return_value = {"output": {}}

        with pytest.raises(RuntimeError, match="Failed to parse AI response"):
            analyze_resume("Resume text", "Job description")

    def test_raises_on_client_error(self, client):
        client.converse.side_effect = ClientError(
            {"Error": {"Code": "ThrottlingException", "Message": "Too many requests"}},
            "Converse",
        )

        with pytest.raises(RuntimeError, match="AI analysis failed"):
            analyze_resume("Resume text", "Job description")

    def test_sends_converse_request(self, client):
        client.converse.return_value = converse_response(json.dumps(VALID_RESPONSE))

        analyze_resume("Resume text here", "Job description here")

        client.converse.assert_called_once()
        kwargs = client.converse.call_args.kwargs
        assert kwargs["modelId"] == "us.anthropic.claude-sonnet-4-6"
        assert kwargs["system"] == [{"text": kwargs["system"][0]["text"]}]
        assert "resume analyst" in kwargs["system"][0]["text"]
        assert kwargs["inferenceConfig"] == {"maxTokens": 2000, "temperature": 0.1}

        (message,) = kwargs["messages"]
        assert message["role"] == "user"
        (block,) = message["content"]
        assert "Resume text here" in block["text"]
        assert "Job description here" in block["text"]

    def test_truncates_long_inputs(self, client):
        client.converse.return_value = converse_response(json.dumps(VALID_RESPONSE))

        analyze_resume("R" * 7000, "J" * 3000)

        text = client.converse.call_args.kwargs["messages"][0]["content"][0]["text"]
        assert "R" * 6000 in text and "R" * 6001 not in text
        assert "J" * 2000 in text and "J" * 2001 not in text


def _find_key(node, key):
    """True if `key` appears anywhere in a nested dict/list."""
    if isinstance(node, dict):
        return key in node or any(_find_key(v, key) for v in node.values())
    if isinstance(node, list):
        return any(_find_key(v, key) for v in node)
    return False


class TestToolUse:
    def test_returns_tool_input_without_text_parsing(self, client):
        client.converse.return_value = tool_response(VALID_RESPONSE)

        result = analyze_resume("Resume text", "Job description")

        assert result == VALID_RESPONSE

    def test_request_forces_the_tool(self, client):
        client.converse.return_value = tool_response(VALID_RESPONSE)

        analyze_resume("Resume text", "Job description")

        tool_config = client.converse.call_args.kwargs["toolConfig"]
        (tool,) = tool_config["tools"]
        assert tool["toolSpec"]["name"] == "submit_analysis"
        assert tool_config["toolChoice"] == {"tool": {"name": "submit_analysis"}}

    def test_tool_schema_describes_the_analysis_fields(self, client):
        client.converse.return_value = tool_response(VALID_RESPONSE)

        analyze_resume("Resume text", "Job description")

        schema = client.converse.call_args.kwargs["toolConfig"]["tools"][0]["toolSpec"]["inputSchema"]["json"]
        assert schema["type"] == "object"
        assert set(schema["properties"]) == {
            "overall_score", "categories", "skills", "experience", "education", "suggestions",
        }
        # Nested models are inlined, so the schema has no references
        assert not _find_key(schema, "$ref")
        assert not _find_key(schema, "$defs")
        assert schema["properties"]["categories"]["items"]["properties"]["name"]["type"] == "string"

    def test_falls_back_to_text_when_no_tool_call(self, client):
        client.converse.return_value = converse_response(json.dumps(VALID_RESPONSE))

        result = analyze_resume("Resume text", "Job description")

        assert result["overall_score"] == 72

    def test_falls_back_to_text_when_a_different_tool_was_called(self, client):
        client.converse.return_value = tool_response({"x": 1}, name="other_tool")

        with pytest.raises(RuntimeError, match="Failed to parse AI response"):
            analyze_resume("Resume text", "Job description")

    def test_no_tool_config_when_tool_use_disabled(self, client, monkeypatch):
        from app.config import get_settings

        monkeypatch.setenv("BEDROCK_USE_TOOL", "false")
        get_settings.cache_clear()
        client.converse.return_value = converse_response(json.dumps(VALID_RESPONSE))

        result = analyze_resume("Resume text", "Job description")

        assert "toolConfig" not in client.converse.call_args.kwargs
        assert result["overall_score"] == 72

    def test_tool_use_disabled_ignores_a_tool_call(self, client, monkeypatch):
        from app.config import get_settings

        monkeypatch.setenv("BEDROCK_USE_TOOL", "false")
        get_settings.cache_clear()
        client.converse.return_value = tool_response(VALID_RESPONSE)

        with pytest.raises(RuntimeError, match="Failed to parse AI response"):
            analyze_resume("Resume text", "Job description")
