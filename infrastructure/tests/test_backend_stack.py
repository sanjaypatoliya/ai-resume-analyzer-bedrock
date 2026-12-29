import json
import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import assertions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks.auth_stack import AuthStack  # noqa: E402
from stacks.backend_stack import BackendStack  # noqa: E402
from stacks.database_stack import DatabaseStack  # noqa: E402
from stacks.storage_stack import StorageStack  # noqa: E402

ENV = cdk.Environment(account="111111111111", region="us-east-1")


@pytest.fixture(scope="module")
def template() -> assertions.Template:
    app = cdk.App()
    storage = StorageStack(app, "S", env_name="t", env=ENV)
    db = DatabaseStack(app, "D", env_name="t", env=ENV)
    auth = AuthStack(app, "A", env_name="t", env=ENV)
    backend = BackendStack(
        app,
        "B",
        env_name="t",
        bucket=storage.bucket,
        table=db.table,
        jobs_table=db.jobs_table,
        candidates_table=db.candidates_table,
        user_pool=auth.user_pool,
        user_pool_client=auth.user_pool_client,
        env=ENV,
    )
    return assertions.Template.from_stack(backend)


def _container_env(template: assertions.Template) -> dict:
    tasks = template.find_resources("AWS::ECS::TaskDefinition")
    assert len(tasks) == 1
    container = next(iter(tasks.values()))["Properties"]["ContainerDefinitions"][0]
    return {e["Name"]: e["Value"] for e in container["Environment"]}


def test_cognito_settings_reach_the_container(template: assertions.Template) -> None:
    env = _container_env(template)
    assert env["COGNITO_REGION"] == "us-east-1"
    # The ids come from the Auth stack (exported and imported), not typed in
    assert "Fn::ImportValue" in json.dumps(env["COGNITO_USER_POOL_ID"])
    assert "Fn::ImportValue" in json.dumps(env["COGNITO_CLIENT_ID"])


def test_table_and_model_settings_are_kept(template: assertions.Template) -> None:
    env = _container_env(template)
    for name in ("DYNAMODB_TABLE", "DYNAMODB_JOBS_TABLE", "DYNAMODB_CANDIDATES_TABLE", "S3_BUCKET"):
        assert name in env
    assert env["BEDROCK_MODEL_ID"] == "us.anthropic.claude-sonnet-4-6"
    assert env["BEDROCK_REGION"] == "us-east-1"
