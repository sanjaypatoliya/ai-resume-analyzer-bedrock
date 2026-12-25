import json
import shutil
import subprocess
import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import assertions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks.frontend_stack import SPA_REWRITE_JS, FrontendStack  # noqa: E402

ENV = cdk.Environment(account="111111111111", region="us-east-1")


@pytest.fixture(scope="module")
def template() -> assertions.Template:
    stack = FrontendStack(cdk.App(), "F", env_name="t", backend_url="http://alb.example.com", env=ENV)
    return assertions.Template.from_stack(stack)


def _config(template: assertions.Template) -> dict:
    dists = template.find_resources("AWS::CloudFront::Distribution")
    assert len(dists) == 1
    return next(iter(dists.values()))["Properties"]["DistributionConfig"]


def test_no_custom_error_responses(template: assertions.Template) -> None:
    # They apply to every behavior, so they would rewrite the API's real 403 and 404 answers.
    assert "CustomErrorResponses" not in _config(template)


def test_only_the_site_behavior_has_the_rewrite_function(template: assertions.Template) -> None:
    config = _config(template)
    default = config["DefaultCacheBehavior"]
    assert [a["EventType"] for a in default["FunctionAssociations"]] == ["viewer-request"]
    api = [b for b in config["CacheBehaviors"] if b["PathPattern"] == "/api/v1/*"]
    assert len(api) == 1
    assert "FunctionAssociations" not in api[0]


def test_function_is_cloudfront_js_2(template: assertions.Template) -> None:
    template.has_resource_properties(
        "AWS::CloudFront::Function",
        {"FunctionConfig": {"Runtime": "cloudfront-js-2.0"}},
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to run the function")
@pytest.mark.parametrize(
    "uri, expected",
    [
        ("/", "/index.html"),
        ("/login", "/index.html"),
        ("/jobs/abc-123", "/index.html"),
        ("/admin/users", "/index.html"),
        ("/index.html", "/index.html"),
        ("/assets/index-CmkL7poY.js", "/assets/index-CmkL7poY.js"),
        ("/assets/index-DC3bxxmw.css", "/assets/index-DC3bxxmw.css"),
        ("/favicon.ico", "/favicon.ico"),
    ],
)
def test_rewrite_function_behaviour(uri: str, expected: str) -> None:
    script = SPA_REWRITE_JS + "\nconsole.log(JSON.stringify(handler({request: {uri: %s}}).uri));" % json.dumps(uri)
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == expected
