import asyncio
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

from app.services import analysis_service
from app.services.bedrock_service import BedrockError

ANALYSIS = {
    "overall_score": 75,
    "categories": [{"name": "Skills Match", "score": 80, "rationale": "Good"}],
    "skills": ["Python"],
    "experience": [{"title": "Dev", "company": "Acme", "duration": "2021-2024"}],
    "education": [{"degree": "BS CS", "institution": "Uni", "year": "2020"}],
    "suggestions": ["Add more keywords"],
}


@pytest.fixture(autouse=True)
def results_table():
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        table = dynamodb.create_table(
            TableName="test-results",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()
        yield table


def _run():
    return asyncio.run(analysis_service.run_analysis("uploads/uuid/resume.pdf", "Python developer"))


class TestRunAnalysis:
    def test_passes_resume_text_and_job_description_to_the_model(self):
        with patch("app.services.analysis_service.extract_text", return_value="Resume text") as extract, \
             patch("app.services.analysis_service.analyze_resume", return_value=ANALYSIS) as analyze:
            _run()

        extract.assert_called_once_with("uploads/uuid/resume.pdf")
        analyze.assert_called_once_with(resume_text="Resume text", job_description="Python developer")

    def test_builds_and_saves_the_result(self, results_table):
        with patch("app.services.analysis_service.extract_text", return_value="Resume text"), \
             patch("app.services.analysis_service.analyze_resume", return_value=ANALYSIS):
            result = _run()

        assert result.overall_score == 75
        assert result.file_name == "resume.pdf"
        assert results_table.get_item(Key={"id": result.id})["Item"]["id"] == result.id

    def test_bedrock_error_propagates_and_nothing_is_saved(self, results_table):
        error = BedrockError("AccessDeniedException", "AI service is unavailable")
        with patch("app.services.analysis_service.extract_text", return_value="Resume text"), \
             patch("app.services.analysis_service.analyze_resume", side_effect=error):
            with pytest.raises(BedrockError) as exc:
                _run()

        assert exc.value is error
        assert results_table.scan()["Items"] == []
