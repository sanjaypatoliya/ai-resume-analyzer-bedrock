import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import assertions

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks.auth_stack import AuthStack  # noqa: E402


def _template(env_name: str) -> assertions.Template:
    return assertions.Template.from_stack(AuthStack(cdk.App(), "Auth", env_name=env_name))


@pytest.fixture(scope="module")
def dev() -> assertions.Template:
    return _template("dev")


@pytest.fixture(scope="module")
def prod() -> assertions.Template:
    return _template("prod")


def test_only_admins_can_create_users(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::Cognito::UserPool",
        {"AdminCreateUserConfig": {"AllowAdminCreateUserOnly": True}, "UsernameAttributes": ["email"]},
    )


def test_password_policy_and_no_mfa(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::Cognito::UserPool",
        {"MfaConfiguration": "OFF", "Policies": {"PasswordPolicy": assertions.Match.object_like({"MinimumLength": 12})}},
    )


def test_client_is_public_srp_only(dev: assertions.Template) -> None:
    dev.has_resource_properties(
        "AWS::Cognito::UserPoolClient",
        {
            "GenerateSecret": False,
            "ExplicitAuthFlows": ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
            "PreventUserExistenceErrors": "ENABLED",
            "AccessTokenValidity": 60,
            "RefreshTokenValidity": 10080,
        },
    )


def test_client_has_no_oauth_or_hosted_ui(dev: assertions.Template) -> None:
    (client,) = dev.find_resources("AWS::Cognito::UserPoolClient").values()
    props = client["Properties"]
    assert props["AllowedOAuthFlowsUserPoolClient"] is False
    for key in ("AllowedOAuthFlows", "AllowedOAuthScopes", "CallbackURLs", "SupportedIdentityProviders"):
        assert key not in props


def test_both_groups_exist_and_nothing_else(dev: assertions.Template) -> None:
    groups = dev.find_resources("AWS::Cognito::UserPoolGroup")
    assert sorted(g["Properties"]["GroupName"] for g in groups.values()) == ["admin", "recruiter"]


def test_outputs(dev: assertions.Template) -> None:
    outputs = dev.to_json()["Outputs"]
    assert set(outputs) == {"UserPoolId", "UserPoolClientId", "AuthRegion"}


def test_dev_is_deleted_on_destroy(dev: assertions.Template) -> None:
    dev.has_resource("AWS::Cognito::UserPool", {"DeletionPolicy": "Delete", "UpdateReplacePolicy": "Delete"})
    dev.has_resource_properties("AWS::Cognito::UserPool", {"DeletionProtection": "INACTIVE"})


def test_non_dev_is_retained_and_protected(prod: assertions.Template) -> None:
    prod.has_resource("AWS::Cognito::UserPool", {"DeletionPolicy": "Retain", "UpdateReplacePolicy": "Retain"})
    prod.has_resource_properties("AWS::Cognito::UserPool", {"DeletionProtection": "ACTIVE"})
