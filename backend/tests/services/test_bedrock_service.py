import json
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)

from app.services.bedrock_service import BedrockError, analyze_resume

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

# What analyze_resume returns for VALID_RESPONSE: the optional candidate fields come back as None
WITH_NO_CANDIDATE = {**VALID_RESPONSE, "candidate_name": None, "candidate_email": None}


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

        with pytest.raises(BedrockError, match="busy"):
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

        assert result == WITH_NO_CANDIDATE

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
            "candidate_name", "candidate_email",
        }
        # The candidate fields are optional: the model may leave them out
        assert not {"candidate_name", "candidate_email"} & set(schema["required"])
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


def _without(data: dict, key: str) -> dict:
    return {k: v for k, v in data.items() if k != key}


class TestValidationAndRetry:
    def test_returns_validated_dict_with_same_keys(self, client):
        client.converse.return_value = tool_response(VALID_RESPONSE)

        result = analyze_resume("Resume text", "Job description")

        assert result == WITH_NO_CANDIDATE
        assert isinstance(result, dict)

    def test_returns_candidate_name_and_email_when_given(self, client):
        data = {**VALID_RESPONSE, "candidate_name": "Asha Rao", "candidate_email": "asha@example.com"}
        client.converse.return_value = tool_response(data)

        result = analyze_resume("Resume text", "Job description")

        assert result["candidate_name"] == "Asha Rao"
        assert result["candidate_email"] == "asha@example.com"

    def test_null_candidate_fields_are_kept_as_none(self, client):
        data = {**VALID_RESPONSE, "candidate_name": None, "candidate_email": None}
        client.converse.return_value = tool_response(data)

        result = analyze_resume("Resume text", "Job description")

        assert result["candidate_name"] is None
        assert result["candidate_email"] is None

    def test_prompt_asks_for_candidate_fields_without_guessing(self, client):
        client.converse.return_value = tool_response(VALID_RESPONSE)

        analyze_resume("Resume text", "Job description")

        prompt = client.converse.call_args.kwargs["messages"][0]["content"][0]["text"]
        assert "candidate_name" in prompt and "candidate_email" in prompt
        assert "Never guess" in prompt

    def test_drops_extra_keys(self, client):
        client.converse.return_value = tool_response({**VALID_RESPONSE, "extra": "ignored"})

        result = analyze_resume("Resume text", "Job description")

        assert "extra" not in result

    def test_retries_once_then_returns_good_result(self, client):
        client.converse.side_effect = [
            tool_response(_without(VALID_RESPONSE, "skills")),
            tool_response(VALID_RESPONSE),
        ]

        result = analyze_resume("Resume text", "Job description")

        assert result == WITH_NO_CANDIDATE
        assert client.converse.call_count == 2

    def test_retry_sends_the_same_request(self, client):
        client.converse.side_effect = [
            converse_response("not json"),
            tool_response(VALID_RESPONSE),
        ]

        analyze_resume("Resume text", "Job description")

        first, second = client.converse.call_args_list
        assert first.kwargs == second.kwargs

    def test_gives_up_after_two_attempts(self, client):
        client.converse.return_value = tool_response(_without(VALID_RESPONSE, "skills"))

        with pytest.raises(RuntimeError, match="Failed to parse AI response"):
            analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 2

    def test_wrong_type_in_tool_input_is_retried(self, client):
        client.converse.side_effect = [
            tool_response({**VALID_RESPONSE, "overall_score": "high"}),
            tool_response(VALID_RESPONSE),
        ]

        result = analyze_resume("Resume text", "Job description")

        assert result["overall_score"] == 72
        assert client.converse.call_count == 2

    def test_non_integer_score_is_retried(self, client):
        client.converse.side_effect = [
            tool_response({**VALID_RESPONSE, "overall_score": 72.5}),
            tool_response(VALID_RESPONSE),
        ]

        analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 2

    def test_valid_json_text_that_fails_validation_is_retried(self, client):
        client.converse.side_effect = [
            converse_response(json.dumps({"overall_score": 50})),
            converse_response(json.dumps(VALID_RESPONSE)),
        ]

        result = analyze_resume("Resume text", "Job description")

        assert result == WITH_NO_CANDIDATE
        assert client.converse.call_count == 2

    def test_json_list_instead_of_object_is_retried(self, client):
        client.converse.side_effect = [
            converse_response("[1, 2, 3]"),  # valid JSON, but a list, not an object
            converse_response(json.dumps(VALID_RESPONSE)),
        ]

        analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 2

    def test_unexpected_shape_is_retried(self, client):
        client.converse.side_effect = [{"output": {}}, tool_response(VALID_RESPONSE)]

        analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 2

    def test_client_error_is_not_retried(self, client):
        client.converse.side_effect = ClientError(
            {"Error": {"Code": "ThrottlingException", "Message": "Too many requests"}},
            "Converse",
        )

        with pytest.raises(BedrockError, match="busy"):
            analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 1

    def test_client_error_on_retry_is_raised(self, client):
        client.converse.side_effect = [
            tool_response(_without(VALID_RESPONSE, "skills")),
            ClientError({"Error": {"Code": "ModelTimeoutException", "Message": "slow"}}, "Converse"),
        ]

        with pytest.raises(BedrockError, match="timed out"):
            analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 2

    def test_validation_logs_do_not_contain_input_values(self, client):
        from structlog.testing import capture_logs

        secret = "SECRET-RESUME-DETAIL"
        client.converse.return_value = tool_response({**VALID_RESPONSE, "overall_score": secret})

        with capture_logs() as logs, pytest.raises(RuntimeError):
            analyze_resume("Resume text", "Job description")

        assert secret not in str(logs)
        problems = [p for entry in logs for p in entry.get("problems", [])]
        assert any(p.startswith("overall_score:") for p in problems)


def aws_error(code: str, message: str = "aws side message", request_id: str = "req-123") -> ClientError:
    return ClientError(
        {
            "Error": {"Code": code, "Message": message},
            "ResponseMetadata": {"HTTPStatusCode": 400, "RequestId": request_id},
        },
        "Converse",
    )


class TestBedrockErrors:
    @pytest.mark.parametrize(
        ("aws_code", "message", "retryable"),
        [
            ("ThrottlingException", "busy", True),
            ("ModelTimeoutException", "timed out", True),
            ("AccessDeniedException", "AI analysis failed", False),
            ("ValidationException", "AI analysis failed", False),
            ("SomethingNewException", "AI analysis failed", False),
        ],
    )
    def test_aws_error_codes(self, client, aws_code, message, retryable):
        client.converse.side_effect = aws_error(aws_code)

        with pytest.raises(BedrockError, match=message) as exc_info:
            analyze_resume("Resume text", "Job description")

        assert exc_info.value.code == aws_code
        assert exc_info.value.retryable is retryable

    def test_is_a_runtime_error(self, client):
        client.converse.side_effect = aws_error("ThrottlingException")

        with pytest.raises(RuntimeError):
            analyze_resume("Resume text", "Job description")

    def test_chains_the_original_error(self, client):
        original = aws_error("AccessDeniedException")
        client.converse.side_effect = original

        with pytest.raises(BedrockError) as exc_info:
            analyze_resume("Resume text", "Job description")

        assert exc_info.value.__cause__ is original

    def test_missing_error_code_maps_to_unknown(self, client):
        client.converse.side_effect = ClientError({"Error": {}}, "Converse")

        with pytest.raises(BedrockError) as exc_info:
            analyze_resume("Resume text", "Job description")

        assert exc_info.value.code == "UnknownError"
        assert exc_info.value.retryable is False

    def test_read_timeout_maps_to_model_timeout(self, client):
        client.converse.side_effect = ReadTimeoutError(endpoint_url="https://bedrock-runtime")

        with pytest.raises(BedrockError, match="timed out") as exc_info:
            analyze_resume("Resume text", "Job description")

        assert exc_info.value.code == "ModelTimeoutException"
        assert exc_info.value.retryable is True

    @pytest.mark.parametrize(
        "error",
        [
            EndpointConnectionError(endpoint_url="https://bedrock-runtime"),
            ConnectTimeoutError(endpoint_url="https://bedrock-runtime"),
        ],
    )
    def test_connection_failures_map_to_service_unavailable(self, client, error):
        client.converse.side_effect = error

        with pytest.raises(BedrockError, match="unavailable") as exc_info:
            analyze_resume("Resume text", "Job description")

        assert exc_info.value.code == "ServiceUnavailableException"
        assert exc_info.value.retryable is True

    def test_message_does_not_contain_aws_text(self, client):
        client.converse.side_effect = aws_error(
            "ValidationException", message="arn:aws:bedrock:us-east-1:123456789012:secret"
        )

        with pytest.raises(BedrockError) as exc_info:
            analyze_resume("Resume text", "Job description")

        assert "123456789012" not in str(exc_info.value)
        assert "arn:" not in str(exc_info.value)

    def test_logs_code_and_request_id_but_no_prompt_text(self, client):
        from structlog.testing import capture_logs

        client.converse.side_effect = aws_error("ThrottlingException", request_id="req-abc")

        with capture_logs() as logs, pytest.raises(BedrockError):
            analyze_resume("SECRET-RESUME-DETAIL", "SECRET-JOB-DETAIL")

        (entry,) = [log for log in logs if log["event"] == "bedrock_failed"]
        assert entry["code"] == "ThrottlingException"
        assert entry["request_id"] == "req-abc"
        assert "SECRET" not in str(logs)

    def test_parse_failure_is_not_a_bedrock_error(self, client):
        client.converse.return_value = converse_response("not json")

        with pytest.raises(RuntimeError) as exc_info:
            analyze_resume("Resume text", "Job description")

        assert not isinstance(exc_info.value, BedrockError)

    def test_no_retry_on_aws_error(self, client):
        client.converse.side_effect = aws_error("ThrottlingException")

        with pytest.raises(BedrockError):
            analyze_resume("Resume text", "Job description")

        assert client.converse.call_count == 1
