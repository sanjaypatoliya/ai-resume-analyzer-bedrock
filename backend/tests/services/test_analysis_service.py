from unittest.mock import patch

import pytest

from app.services import analysis_service
from app.services.bedrock_service import BedrockError

ANALYSIS = {"overall_score": 75, "categories": [], "skills": [], "experience": [], "education": [], "suggestions": []}


def test_passes_resume_text_and_job_description_to_the_model():
    with patch("app.services.analysis_service.extract_text", return_value="Resume text") as extract, \
         patch("app.services.analysis_service.analyze_resume", return_value=ANALYSIS) as analyze:
        result = analysis_service.analyze_file("uploads/u/job/x/resume.pdf", "Python developer")

    extract.assert_called_once_with("uploads/u/job/x/resume.pdf")
    analyze.assert_called_once_with(resume_text="Resume text", job_description="Python developer")
    assert result == ANALYSIS


def test_bedrock_error_propagates():
    error = BedrockError("AccessDeniedException", "AI service is unavailable")
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", side_effect=error):
        with pytest.raises(BedrockError) as exc:
            analysis_service.analyze_file("k", "jd")
    assert exc.value is error


def test_unreadable_resume_propagates():
    with patch("app.services.analysis_service.extract_text", side_effect=RuntimeError("No text found")):
        with pytest.raises(RuntimeError, match="No text found"):
            analysis_service.analyze_file("k", "jd")
