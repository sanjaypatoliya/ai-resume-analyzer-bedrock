import aws_cdk as cdk
from aws_cdk import (
    aws_ec2 as ec2,
    aws_ecs as ecs,
    aws_ecs_patterns as ecs_patterns,
    aws_iam as iam,
    aws_s3 as s3,
    aws_dynamodb as dynamodb,
    aws_ecr_assets as ecr_assets,
    aws_cognito as cognito,
)
from constructs import Construct

# Claude Sonnet 4.6 through the US cross-region inference profile. The regions are the ones the
# profile routes to; re-check with bedrock get_inference_profile if Bedrock starts denying calls.
BEDROCK_PROFILE_ID = "us.anthropic.claude-sonnet-4-6"
BEDROCK_FOUNDATION_MODEL = "anthropic.claude-sonnet-4-6"
BEDROCK_ROUTED_REGIONS = ["us-east-1", "us-east-2", "us-west-2"]


class BackendStack(cdk.Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        bucket: s3.Bucket,
        table: dynamodb.Table,
        jobs_table: dynamodb.Table,
        candidates_table: dynamodb.Table,
        user_pool: cognito.IUserPool,
        user_pool_client: cognito.IUserPoolClient,
        **kwargs,  # type: ignore[no-untyped-def]
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # VPC — 2 AZs, 1 NAT gateway to keep costs low
        vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=1,
        )

        # ECS Cluster
        cluster = ecs.Cluster(self, "Cluster", vpc=vpc, cluster_name=f"resume-parser-{env_name}")

        # IAM role for the Fargate task
        task_role = iam.Role(
            self,
            "TaskRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
        )

        # S3 permissions
        bucket.grant_read_write(task_role)

        # DynamoDB permissions
        table.grant_read_write_data(task_role)
        jobs_table.grant_read_write_data(task_role)  # includes the owner index
        candidates_table.grant_read_write_data(task_role)

        # Textract permissions
        task_role.add_to_policy(
            iam.PolicyStatement(
                actions=["textract:DetectDocumentText", "textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"],
                resources=["*"],
            )
        )

        # Bedrock permissions: Converse needs InvokeModel on the inference profile and on the
        # foundation model in every region the profile routes to (checked with get_inference_profile).
        task_role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=[
                    f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/{BEDROCK_PROFILE_ID}",
                    *[
                        f"arn:aws:bedrock:{region}::foundation-model/{BEDROCK_FOUNDATION_MODEL}"
                        for region in BEDROCK_ROUTED_REGIONS
                    ],
                ],
            )
        )

        # Fargate service with ALB
        fargate_service = ecs_patterns.ApplicationLoadBalancedFargateService(
            self,
            "FargateService",
            cluster=cluster,
            cpu=256,
            memory_limit_mib=512,
            desired_count=1,
            task_image_options=ecs_patterns.ApplicationLoadBalancedTaskImageOptions(
                image=ecs.ContainerImage.from_asset(
                    "../backend",
                    platform=ecr_assets.Platform.LINUX_AMD64,
                ),
                container_port=8000,
                task_role=task_role,
                environment={
                    "APP_ENV": env_name,
                    "AWS_REGION": self.region,
                    "S3_BUCKET": bucket.bucket_name,
                    "S3_PRESIGNED_URL_EXPIRY": "300",
                    "DYNAMODB_TABLE": table.table_name,
                    "DYNAMODB_JOBS_TABLE": jobs_table.table_name,
                    "DYNAMODB_CANDIDATES_TABLE": candidates_table.table_name,
                    "BEDROCK_MODEL_ID": BEDROCK_PROFILE_ID,
                    "BEDROCK_REGION": "us-east-1",
                    # Public identifiers the API needs to check sign-in tokens
                    "COGNITO_USER_POOL_ID": user_pool.user_pool_id,
                    "COGNITO_CLIENT_ID": user_pool_client.user_pool_client_id,
                    "COGNITO_REGION": user_pool.stack.region,
                },
            ),
            public_load_balancer=True,
            service_name=f"resume-parser-backend-{env_name}",
        )

        # Health check
        fargate_service.target_group.configure_health_check(
            path="/health",
            healthy_http_codes="200",
        )

        # Scale down to 0 when not in use (manual control)
        fargate_service.service.auto_scale_task_count(
            max_capacity=2,
            min_capacity=1,
        )

        # Increase ALB idle timeout to match CloudFront max (60s) + buffer
        fargate_service.load_balancer.set_attribute("idle_timeout.timeout_seconds", "120")

        self.alb_dns = fargate_service.load_balancer.load_balancer_dns_name

        cdk.CfnOutput(self, "BackendUrl", value=f"http://{self.alb_dns}")
        cdk.CfnOutput(self, "ALBDnsName", value=self.alb_dns)
