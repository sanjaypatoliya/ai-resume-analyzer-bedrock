import aws_cdk as cdk
from aws_cdk import aws_cognito as cognito
from constructs import Construct


class AuthStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, env_name: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(scope, construct_id, **kwargs)

        is_dev = env_name == "dev"

        # Admins create users; nobody can sign themselves up.
        # Sign-in attributes cannot be changed after the pool is created.
        self.user_pool = cognito.UserPool(
            self,
            "UserPool",
            user_pool_name=f"resume-parser-{env_name}",
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            auto_verify=cognito.AutoVerifiedAttrs(email=True),
            standard_attributes=cognito.StandardAttributes(
                email=cognito.StandardAttribute(required=True, mutable=True),
            ),
            password_policy=cognito.PasswordPolicy(
                min_length=12,
                require_lowercase=True,
                require_uppercase=True,
                require_digits=True,
                require_symbols=True,
            ),
            mfa=cognito.Mfa.OFF,
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            removal_policy=cdk.RemovalPolicy.DESTROY if is_dev else cdk.RemovalPolicy.RETAIN,
            deletion_protection=not is_dev,
        )

        # Public client for the browser: no secret (a browser cannot keep one),
        # SRP only so the password is never sent to the server, no hosted UI.
        self.user_pool_client = self.user_pool.add_client(
            "WebClient",
            user_pool_client_name=f"resume-parser-web-{env_name}",
            generate_secret=False,
            auth_flows=cognito.AuthFlow(user_srp=True),
            prevent_user_existence_errors=True,
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(7),
            enable_token_revocation=True,
        )

        # No hosted UI: CDK turns OAuth on by default, so switch it off. Amplify
        # signs in directly against the pool with SRP.
        cfn_client = self.user_pool_client.node.default_child
        cfn_client.add_property_override("AllowedOAuthFlowsUserPoolClient", False)  # type: ignore[union-attr]
        cfn_client.add_property_deletion_override("AllowedOAuthFlows")  # type: ignore[union-attr]
        cfn_client.add_property_deletion_override("AllowedOAuthScopes")  # type: ignore[union-attr]
        cfn_client.add_property_deletion_override("SupportedIdentityProviders")  # type: ignore[union-attr]
        cfn_client.add_property_deletion_override("CallbackURLs")  # type: ignore[union-attr]

        # Roles. The group names show up in the token as "cognito:groups".
        # A user in no group gets no access.
        for group_name, description in (
            ("admin", "Can manage jobs and see every candidate"),
            ("recruiter", "Can manage their own jobs and candidates"),
        ):
            cognito.CfnUserPoolGroup(
                self,
                f"{group_name.capitalize()}Group",
                user_pool_id=self.user_pool.user_pool_id,
                group_name=group_name,
                description=description,
            )

        # The frontend (Amplify) needs these three values.
        cdk.CfnOutput(self, "UserPoolId", value=self.user_pool.user_pool_id)
        cdk.CfnOutput(self, "UserPoolClientId", value=self.user_pool_client.user_pool_client_id)
        cdk.CfnOutput(self, "AuthRegion", value=self.region)
