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
