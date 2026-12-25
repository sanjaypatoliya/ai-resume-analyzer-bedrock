import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import assertions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks.database_stack import DatabaseStack  # noqa: E402


def _template(env_name: str) -> assertions.Template:
    return assertions.Template.from_stack(DatabaseStack(cdk.App(), "Db", env_name=env_name))


@pytest.fixture(scope="module")
def dev() -> assertions.Template:
    return _template("dev")


@pytest.fixture(scope="module")
def prod() -> assertions.Template:
    return _template("prod")


def _jobs_table(template: assertions.Template) -> dict:
    tables = [
        t for t in template.find_resources("AWS::DynamoDB::Table").values()
        if t["Properties"]["TableName"].startswith("resume-analyzer-jobs-")
    ]
    (table,) = tables
    return table


def _candidates_table(template: assertions.Template) -> dict:
    tables = [
        t for t in template.find_resources("AWS::DynamoDB::Table").values()
        if t["Properties"]["TableName"].startswith("resume-analyzer-candidates-")
    ]
    (table,) = tables
    return table


def test_three_tables(dev: assertions.Template) -> None:
    names = sorted(t["Properties"]["TableName"] for t in dev.find_resources("AWS::DynamoDB::Table").values())
    assert names == [
        "resume-analyzer-candidates-dev",
        "resume-analyzer-jobs-dev",
        "resume-analyzer-results-dev",
    ]


def test_results_table_is_unchanged(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "TableName": "resume-analyzer-results-dev",
            "KeySchema": [{"AttributeName": "id", "KeyType": "HASH"}],
        },
    )


def test_jobs_table_key_and_owner_index(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "TableName": "resume-analyzer-jobs-dev",
            "KeySchema": [{"AttributeName": "job_id", "KeyType": "HASH"}],
            "BillingMode": "PAY_PER_REQUEST",
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "owner-index",
                    "KeySchema": [
                        {"AttributeName": "owner_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        },
    )


def test_jobs_table_dev_is_deleted_on_destroy(dev: assertions.Template) -> None:
    table = _jobs_table(dev)
    assert table["DeletionPolicy"] == "Delete"
    assert table["Properties"]["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": False}


def test_jobs_table_non_dev_is_retained_with_backups(prod: assertions.Template) -> None:
    table = _jobs_table(prod)
    assert table["DeletionPolicy"] == "Retain"
    assert table["UpdateReplacePolicy"] == "Retain"
    assert table["Properties"]["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": True}


def test_candidates_table_key(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "TableName": "resume-analyzer-candidates-dev",
            "KeySchema": [
                {"AttributeName": "job_id", "KeyType": "HASH"},
                {"AttributeName": "candidate_id", "KeyType": "RANGE"},
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
    )


def test_candidates_table_dev_is_deleted_on_destroy(dev: assertions.Template) -> None:
    table = _candidates_table(dev)
    assert table["DeletionPolicy"] == "Delete"
    assert table["Properties"]["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": False}


def test_candidates_table_non_dev_is_retained_with_backups(prod: assertions.Template) -> None:
    table = _candidates_table(prod)
    assert table["DeletionPolicy"] == "Retain"
    assert table["UpdateReplacePolicy"] == "Retain"
    assert table["Properties"]["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": True}


def test_outputs_keep_old_names_and_add_new_ones(dev: assertions.Template) -> None:
    assert set(dev.to_json()["Outputs"]) == {"TableName", "TableArn", "JobsTableName", "CandidatesTableName"}
