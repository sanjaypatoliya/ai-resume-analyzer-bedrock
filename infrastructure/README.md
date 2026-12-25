# Infrastructure — AWS CDK (Python)

All AWS infrastructure defined as code using AWS CDK (Python).

<a href="https://www.credly.com/badges/0033135c-d9c8-4e74-9166-fb279d5b8459"><img src="../assets/aws-certified-devops-engineer-professional.png" alt="AWS Certified DevOps Engineer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified DevOps Engineer – Professional<br>
[View credential](https://www.credly.com/badges/0033135c-d9c8-4e74-9166-fb279d5b8459)

<br clear="left">

---

## Architecture

```
CloudFront Distribution
  ├── Default behaviour  ──► S3 Bucket (React static files)
  └── /api/v1/*          ──► Application Load Balancer
                                   │
                              ECS Fargate (FastAPI)
                              Private Subnet + NAT Gateway
                                   │
                              S3 Bucket — fetch uploaded PDF
                                   │
                              AWS Textract — extract text (OCR)
                                   │
                              AWS Bedrock (Converse API) — score + suggestions
                              (via NAT Gateway → bedrock-runtime)
                                   │
                              DynamoDB — save analysis result
```

---

## CDK Stacks

| Stack | Description |
|---|---|
| `ResumeParser-Storage-dev` | S3 bucket for resume PDFs |
| `ResumeParser-Database-dev` | DynamoDB table for analysis results |
| `ResumeParser-Backend-dev` | VPC, ECS Fargate, ALB |
| `ResumeParser-Frontend-dev` | CloudFront distribution + S3 static site |
| `ResumeParser-Auth-dev` | Cognito user pool for login (groups `admin` and `recruiter`) |

### StorageStack
- S3 bucket with server-side encryption
- Lifecycle rules to expire uploads after 30 days
- Removal policy: DESTROY (dev environment)

### DatabaseStack
- DynamoDB table (`resume-analyzer-results`)
- PAY_PER_REQUEST billing (no capacity planning)
- Partition key: `id` (string)

### BackendStack
- VPC with 2 AZs and 1 NAT Gateway
- ECS Fargate service (256 CPU, 512MB memory)
- Application Load Balancer (public)
- Task IAM role with least-privilege permissions (S3, DynamoDB, Textract, Bedrock)
- Bedrock access limited to the `us.anthropic.claude-sonnet-4-6` inference profile and the Sonnet 4.6 foundation model in `us-east-1`, `us-east-2` and `us-west-2` (the regions the profile routes to)
- `BEDROCK_MODEL_ID` and `BEDROCK_REGION` set as plain environment variables. No API key or SSM secret is used
- ALB idle timeout: 120s (for Bedrock response time)
- Docker image built for `linux/amd64` (works on Apple Silicon Macs)

### FrontendStack
- S3 bucket (private, block all public access)
- CloudFront distribution with OAC (Origin Access Control)
- `/api/v1/*` behaviour proxies to ALB (fixes mixed content, single HTTPS endpoint)
- CloudFront read timeout: 60s
- SPA routing: 404/403 → `index.html`
- Automatic cache invalidation on deploy

### AuthStack
- Cognito user pool. Only admins can create users; there is no self sign-up
- Sign in with email. Passwords need at least 12 characters. MFA is off
- One public app client with no secret. It allows SRP sign-in only. No hosted UI and no OAuth
- Tokens last 1 hour; the refresh token lasts 7 days
- Groups `admin` and `recruiter`. The group name is in the token as `cognito:groups`. A user in no group gets no access
- Outputs `UserPoolId`, `UserPoolClientId` and `AuthRegion`
- Removal policy: DESTROY for `dev`. Any other env keeps the pool and turns on deletion protection

**Create the first admin by hand** (nobody can sign up, so the first user is made with the AWS CLI; use the pool ID from the stack output):
```bash
aws cognito-idp admin-create-user --user-pool-id <UserPoolId> --username <email> \
  --user-attributes Name=email,Value=<email> Name=email_verified,Value=true
aws cognito-idp admin-add-user-to-group --user-pool-id <UserPoolId> --username <email> --group-name admin
```
Cognito emails a temporary password. Add `--profile resume-analyzer-bedrock` if your default profile is another account.

---

## Project Structure

```
infrastructure/
├── app.py                    # CDK entry point — wires all stacks
├── cdk.json                  # CDK config (profile: resume-analyzer-bedrock)
├── requirements.txt          # CDK Python dependencies
├── stacks/
│   ├── storage_stack.py      # S3 bucket
│   ├── database_stack.py     # DynamoDB table
│   ├── backend_stack.py      # ECS Fargate + ALB + VPC
│   ├── frontend_stack.py     # CloudFront + S3 static site
│   └── auth_stack.py         # Cognito user pool, app client, groups
├── tests/                    # CDK tests (run with `make test-infra`)
├── resume-analyzer-bedrock-1.json  # IAM policy for the deploy user (part 1)
├── resume-analyzer-bedrock-2.json  # IAM policy for the deploy user (part 2)
└── resume-analyzer-bedrock-3.json  # IAM policy for the deploy user (Bedrock)
```

---

## Prerequisites

```bash
npm install -g aws-cdk

# CDK Python dependencies, in a virtual environment (make deploy expects infrastructure/.venv)
cd infrastructure
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd ..
```

Docker must be running when you deploy, because CDK builds the backend image.

---

## One-Time Setup

### 1 — Configure AWS CLI profile

```bash
aws configure --profile resume-analyzer-bedrock
```

### 2 — Enable Bedrock model access

In the Bedrock console (region `us-east-1`), make sure Anthropic Claude Sonnet 4.6 is available to the account. Without it, the first call fails with `AccessDeniedException`. No API key or SSM parameter is needed.

### 3 — Bootstrap CDK (first time only)

```bash
cd infrastructure
cdk bootstrap --profile resume-analyzer-bedrock
```

---

## Deploy

**Via Makefile (recommended — runs tests first):**
```bash
make deploy
```

**Manually:**
```bash
cd frontend && npm run build
cd infrastructure && cdk deploy --all -c env=bedrock
```

CDK reads `profile: resume-analyzer-bedrock` from `cdk.json` automatically.

**Environment name.** Stack and resource names include the env name (`-c env=...`, default `dev`). This repo deploys with `-c env=bedrock` so its names do not clash with the original app's `dev` stacks. `make deploy` and `make destroy` pass `-c env=$(DEPLOY_ENV)`, and `DEPLOY_ENV` defaults to `bedrock` in the Makefile. To use another env, run for example `make deploy DEPLOY_ENV=dev`. Without `make`:
```bash
cd infrastructure && cdk deploy --all -c env=bedrock
```

With a non-`dev` env, the uploads bucket and the DynamoDB table are retained on destroy. Delete them by hand before redeploying (`resume-parser-bedrock-<account>` and `resume-analyzer-results-bedrock`).

---

## Destroy

```bash
cd infrastructure
cdk destroy --all
```

> This deletes all AWS resources including S3 buckets and DynamoDB data.

---

## IAM Deploy Permissions

The `resume-analyzer-bedrock` IAM user needs the policies in:
- `resume-analyzer-bedrock-1.json` — S3, Textract, DynamoDB, CloudFormation, ECR, SSM, STS (assume the `cdk-*` roles)
- `resume-analyzer-bedrock-2.json` — ECS, EC2, ELB, IAM, CloudFront, CloudWatch Logs
- `resume-analyzer-bedrock-3.json` — Bedrock: invoke on the inference profile and its routed models, plus read-only inspect actions

Create each file as a managed policy (AWS Console → IAM → Policies → Create policy → JSON; a managed policy is limited to 6,144 characters, which is why the permissions are split) and attach all three to the user (IAM → Users → Add permissions → Attach policies directly).


## Author

**Sanjay Patoliya**

AWS Certified DevOps Engineer – Professional · [View credential](https://www.credly.com/badges/0033135c-d9c8-4e74-9166-fb279d5b8459)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
