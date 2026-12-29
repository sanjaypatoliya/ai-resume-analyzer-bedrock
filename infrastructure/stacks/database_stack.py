import aws_cdk as cdk
from aws_cdk import aws_dynamodb as dynamodb
from constructs import Construct


class DatabaseStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, env_name: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(scope, construct_id, **kwargs)

        self.table = dynamodb.Table(
            self,
            "ResultsTable",
            table_name=f"resume-analyzer-results-{env_name}",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=cdk.RemovalPolicy.DESTROY if env_name == "dev" else cdk.RemovalPolicy.RETAIN,
            point_in_time_recovery=env_name != "dev",
        )

        # Jobs created by recruiters. Each row stores the owner's Cognito `sub`.
        # The index lets the API list one owner's jobs with a query, not a scan.
        self.jobs_table = dynamodb.Table(
            self,
            "JobsTable",
            table_name=f"resume-analyzer-jobs-{env_name}",
            partition_key=dynamodb.Attribute(
                name="job_id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=cdk.RemovalPolicy.DESTROY if env_name == "dev" else cdk.RemovalPolicy.RETAIN,
            point_in_time_recovery=env_name != "dev",
        )
        self.jobs_table.add_global_secondary_index(
            index_name="owner-index",
            partition_key=dynamodb.Attribute(name="owner_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="created_at", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # Candidates analysed for a job. One partition per job, so a job's candidates are
        # read with one query. `status` is `done` in v2.0 (see the event-driven plan for v2.1).
        self.candidates_table = dynamodb.Table(
            self,
            "CandidatesTable",
            table_name=f"resume-analyzer-candidates-{env_name}",
            partition_key=dynamodb.Attribute(name="job_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="candidate_id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=cdk.RemovalPolicy.DESTROY if env_name == "dev" else cdk.RemovalPolicy.RETAIN,
            point_in_time_recovery=env_name != "dev",
        )

        cdk.CfnOutput(self, "TableName", value=self.table.table_name)
        cdk.CfnOutput(self, "TableArn", value=self.table.table_arn)
        cdk.CfnOutput(self, "JobsTableName", value=self.jobs_table.table_name)
        cdk.CfnOutput(self, "CandidatesTableName", value=self.candidates_table.table_name)
