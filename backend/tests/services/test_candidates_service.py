from unittest.mock import patch

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from app.services import candidates_service

JOB = {"job_id": "j1", "owner_id": "alice", "description": "Python"}
KEY = "uploads/j1/u/cv.pdf"
ANALYSIS = {
    "overall_score": 70,
    "categories": [],
    "skills": [],
    "experience": [],
    "education": [],
    "candidate_name": None,
    "candidate_email": None,
}


@pytest.fixture(autouse=True)
def candidates_table(monkeypatch):
    monkeypatch.setenv("DYNAMODB_CANDIDATES_TABLE", "test-candidates")
    with mock_aws():
        table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="test-candidates",
            KeySchema=[
                {"AttributeName": "job_id", "KeyType": "HASH"},
                {"AttributeName": "candidate_id", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "job_id", "AttributeType": "S"},
                {"AttributeName": "candidate_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()
        yield table


def test_candidate_id_is_stable_per_key():
    assert candidates_service.candidate_id_for(KEY) == candidates_service.candidate_id_for(KEY)
    assert candidates_service.candidate_id_for(KEY) != candidates_service.candidate_id_for(KEY + "x")


def test_parallel_request_keeps_the_row_that_was_stored_first(candidates_table):
    stored = {
        **ANALYSIS,
        "job_id": "j1",
        "candidate_id": candidates_service.candidate_id_for(KEY),
        "overall_score": 99,
    }
    candidates_table.put_item(Item=stored)
    # The first look finds nothing (the other request had not stored yet), the write then loses
    with patch.object(candidates_service, "get_candidate", side_effect=[None, stored]), \
         patch("app.services.analysis_service.analyze_file", return_value=ANALYSIS):
        result = candidates_service.analyze_candidate(JOB, KEY)

    assert result["overall_score"] == 99
    assert candidates_table.scan()["Count"] == 1


def test_other_dynamodb_errors_are_raised():
    error = ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")
    with patch("app.services.analysis_service.analyze_file", return_value=ANALYSIS), \
         patch.object(candidates_service, "_table") as table:
        table.return_value.get_item.return_value = {}
        table.return_value.put_item.side_effect = error
        with pytest.raises(ClientError):
            candidates_service.analyze_candidate(JOB, KEY)


def test_resume_url_refuses_a_key_outside_the_jobs_prefix(candidates_table):
    """A row that points at another job's file is never signed, even if the file exists."""
    candidates_table.put_item(
        Item={"job_id": "j1", "candidate_id": "c1", "s3_key": "uploads/other-job/u/cv.pdf", "created_at": "t", "overall_score": 1}
    )
    with patch("app.services.candidates_service.s3_service") as s3:
        s3.object_exists.return_value = True
        assert candidates_service.resume_url(JOB, "c1") is None
        s3.generate_presigned_download_url.assert_not_called()
