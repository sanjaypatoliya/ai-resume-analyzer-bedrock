import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import assertions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks.storage_stack import StorageStack  # noqa: E402


@pytest.fixture(scope="module", params=["dev", "prod"])
def template(request) -> assertions.Template:
    return assertions.Template.from_stack(StorageStack(cdk.App(), "Storage", env_name=request.param))


def _rules(template: assertions.Template) -> list[dict]:
    bucket = next(iter(template.find_resources("AWS::S3::Bucket").values()))
    return bucket["Properties"]["LifecycleConfiguration"]["Rules"]


def test_uploads_are_never_expired_by_a_lifecycle_rule(template):
    for rule in _rules(template):
        assert rule.get("Prefix") != "uploads/"
        assert "ExpirationInDays" not in rule


def test_old_results_still_move_to_cheaper_storage(template):
    rules = {rule["Id"]: rule for rule in _rules(template)}
    assert rules["archive-old-results"]["Prefix"] == "results/"
    assert rules["archive-old-results"]["Transitions"][0]["StorageClass"] == "STANDARD_IA"
