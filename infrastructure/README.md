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
Browser ── sign in ──► Cognito user pool (AuthStack)

CloudFront Distribution
  ├── Default behaviour  ──► S3 Bucket (React static files)
  └── /api/v1/*          ──► Application Load Balancer
                                   │
                              ECS Fargate (FastAPI, checks the Cognito token and role)
                              Private Subnet + NAT Gateway
                                   │
                              S3 Bucket — resume PDFs (browser uploads with a presigned URL)
                                   │
                              AWS Textract — extract text (OCR)
                                   │
                              AWS Bedrock (Converse API) — score
                              (via NAT Gateway → bedrock-runtime)
                                   │
                              DynamoDB — jobs and candidates (score, analysis)
```

---

## CDK Stacks

| Stack | Description |
|---|---|
| `ResumeParser-Storage-dev` | S3 bucket for resume PDFs |
| `ResumeParser-Database-dev` | DynamoDB tables for jobs and candidates (plus an unused results table from v1) |
| `ResumeParser-Backend-dev` | VPC, ECS Fargate, ALB |
| `ResumeParser-Frontend-dev` | CloudFront distribution + S3 static site |
| `ResumeParser-Auth-dev` | Cognito user pool for login (groups `admin` and `recruiter`) |

The `dev` in the names is the env name; this repo deploys with `-c env=bedrock` (see Deploy).

### StorageStack
- S3 bucket (`resume-parser-<env>-<account>`), all public access blocked, server-side encryption (S3 managed)
- Uploads are stored as `uploads/<job_id>/<uuid>/<file>`. **There is no expiry on `uploads/`**: a resume stays until its candidate, its job or its owner's data is deleted
- A lifecycle rule moves objects under `results/` to Infrequent Access after 30 days
- CORS allows PUT and POST from `http://localhost:5173` and any `https://` origin (needed for browser uploads; tighten it to the CloudFront domain)
- Removal policy: DESTROY with auto-delete of objects for `dev`; any other env retains the bucket

### DatabaseStack
All tables are PAY_PER_REQUEST (no capacity planning).

| Table | Keys | Use |
|---|---|---|
| `resume-analyzer-jobs-<env>` | `job_id` | Jobs. Each row holds the owner's Cognito `sub`. Index `owner-index` (`owner_id`, `created_at`) lists one owner's jobs with a query |
| `resume-analyzer-candidates-<env>` | `job_id` + `candidate_id` | Candidates for a job: score, analysis, stored file key, `status` |
| `resume-analyzer-results-<env>` | `id` | Left over from v1. Still created, no longer used by the app |

- Removal policy: DESTROY for `dev`; any other env retains all three tables
- Point-in-time recovery is on for every non-`dev` env. It can restore the tables to any second in the last 35 days, which includes rows that were deleted on purpose

### BackendStack
- VPC with 2 AZs and 1 NAT Gateway
- ECS Fargate service (256 CPU, 512MB memory)
- Application Load Balancer (public)
- Task IAM role with least-privilege permissions (S3, the three DynamoDB tables and the owner index, Textract, Bedrock)
- Bedrock access limited to the `us.anthropic.claude-sonnet-4-6` inference profile and the Sonnet 4.6 foundation model in `us-east-1`, `us-east-2` and `us-west-2` (the regions the profile routes to)
- `BEDROCK_MODEL_ID` and `BEDROCK_REGION` set as plain environment variables. No API key or SSM secret is used
- The table names are passed as `DYNAMODB_TABLE`, `DYNAMODB_JOBS_TABLE` and `DYNAMODB_CANDIDATES_TABLE`
- Cognito settings are passed as `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` and `COGNITO_REGION`, taken from the Auth stack. The Backend stack depends on the Auth stack, so `cdk deploy --all` creates Auth first
- ALB idle timeout: 120s (for Bedrock response time)
- Docker image built for `linux/amd64` (works on Apple Silicon Macs)

### FrontendStack
- S3 bucket (private, block all public access)
- CloudFront distribution with OAC (Origin Access Control)
- `/api/v1/*` behaviour proxies to ALB (fixes mixed content, single HTTPS endpoint)
- CloudFront read timeout: 60s
- SPA routing: a CloudFront Function on the S3 behaviour sends page paths without a file extension (`/jobs/123`, `/admin/users`) to `/index.html`. There are **no custom error responses**, because CloudFront applies those to the API behaviour as well and would turn the API's real 403 and 404 answers into a 200 page
- Automatic cache invalidation on deploy

### AuthStack
- Cognito user pool. Only admins can create users; there is no self sign-up
- Sign in with email. Passwords need at least 12 characters. MFA is off
- One public app client with no secret. It allows SRP sign-in only. No hosted UI and no OAuth
- Tokens last 1 hour; the refresh token lasts 7 days
- Groups `admin` and `recruiter`. The group name is in the token as `cognito:groups`. A user in no group gets no access
- Outputs `UserPoolId`, `UserPoolClientId` and `AuthRegion`
- Removal policy: DESTROY for `dev`. Any other env keeps the pool and turns on deletion protection

**Create users** (nobody can sign up, so users are made from the command line, the first admin included). From the repo root:
```bash
make create-user email=you@example.com ROLE=admin
make create-user email=colleague@example.com ROLE=recruiter
```
`ROLE` is required and must be `admin` or `recruiter`. It reads the pool id from the `ResumeParser-Auth-<env>` stack (`DEPLOY_ENV`, default `bedrock`), creates the user with a verified email, and adds it to that group. Cognito emails a temporary password; the script never prints it. Running it twice is safe. It uses the `resume-analyzer-bedrock` AWS profile; set `AWS_PROFILE` to use another.

By hand instead (use the pool ID from the stack output):
```bash
aws cognito-idp admin-create-user --user-pool-id <UserPoolId> --username <email> \
  --user-attributes Name=email,Value=<email> Name=email_verified,Value=true
aws cognito-idp admin-add-user-to-group --user-pool-id <UserPoolId> --username <email> --group-name <admin|recruiter>
```

**Find a user's id.** The Users page (`/admin/users`) asks for a user's id, which is the Cognito `sub`:
```bash
aws cognito-idp admin-get-user --user-pool-id <UserPoolId> --username <email> \
  --query "UserAttributes[?Name=='sub'].Value" --output text
```
Check that id before you delete a user's data. Deletes cannot be undone from the app. Deleting the data does not remove the Cognito account; do that last, by hand.

---

## Project Structure

```
infrastructure/
├── app.py                    # CDK entry point — wires all stacks
├── cdk.json                  # CDK config (profile: resume-analyzer-bedrock)
├── requirements.txt          # CDK Python dependencies
├── stacks/
│   ├── storage_stack.py      # S3 bucket (no expiry on uploads)
│   ├── database_stack.py     # DynamoDB: jobs, candidates, unused results table
│   ├── backend_stack.py      # ECS Fargate + ALB + VPC
│   ├── frontend_stack.py     # CloudFront + S3 static site
│   └── auth_stack.py         # Cognito user pool, app client, groups
├── tests/                    # CDK tests (run with `make test-infra`)
├── resume-analyzer-bedrock-1.json  # IAM policy for the deploy user (part 1)
├── resume-analyzer-bedrock-2.json  # IAM policy for the deploy user (part 2)
└── resume-analyzer-bedrock-3.json  # IAM policy for the deploy user (Bedrock, Cognito, DynamoDB backups)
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

**Setup for every terminal.** `cdk` needs the virtual environment active and on the PATH, or it cannot find its Python packages:
```bash
cd infrastructure
source .venv/bin/activate
export PATH=$PWD/.venv/bin:$PATH   # only affects this terminal window
```

**Look before you deploy.** `cdk diff -c env=bedrock` shows what will change. On a first deploy every stack shows as new.

**Order for a first deploy.** The frontend build needs the Cognito values, so deploy the Auth stack first:
```bash
cdk deploy ResumeParser-Auth-bedrock -c env=bedrock
```
Put the outputs `UserPoolId` and `UserPoolClientId` in `frontend/.env` as `VITE_COGNITO_USER_POOL_ID` and `VITE_COGNITO_CLIENT_ID` (and in `backend/.env` if you run the backend locally), then deploy everything. Leave `VITE_API_URL` unset in `frontend/.env` for a deploy. After that, create the first admin with `make create-user email=... ROLE=admin` (see AuthStack). If the ids change later, update `frontend/.env` and redeploy the frontend, or sign-in fails.

**Via Makefile (recommended — runs tests first):**
```bash
make deploy
```

If only the frontend changed, `make deploy-frontend` runs the frontend tests and build, then deploys just the Frontend stack (`--exclusively`, so no other stack is touched).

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

With a non-`dev` env, the uploads bucket, the three DynamoDB tables and the Cognito user pool are retained on destroy. Delete them by hand before redeploying (`resume-parser-bedrock-<account>`, `resume-analyzer-results-bedrock`, `resume-analyzer-jobs-bedrock`, `resume-analyzer-candidates-bedrock` and the user pool). The retained bucket and tables hold resumes and analyses, so check what is in them first. The user pool has deletion protection on; turn it off before deleting.

**Troubleshooting**
- Sign-in fails or says it is not set up: the build has missing or old Cognito ids. Fix `frontend/.env`, then `make deploy-frontend`.
- `NAME_CONFLICT` on redeploy: retained resources from a non-`dev` env (see above).
- `cdk` cannot find Python modules: activate `.venv` and run the `export PATH=...` line above.
- CloudFront 403 on a brand-new account: AWS may block distributions until the account is verified. Open an AWS Support case (Account and billing).

---

## Destroy

```bash
make destroy
```
or, without `make`:
```bash
cd infrastructure
cdk destroy --all -c env=bedrock
```

> With env `dev` this deletes everything, including the S3 bucket and DynamoDB data. With any other env the bucket, tables and user pool are kept (see above).

---

## IAM Deploy Permissions

The `resume-analyzer-bedrock` IAM user needs the policies in:
- `resume-analyzer-bedrock-1.json` — S3, Textract, DynamoDB, CloudFormation, ECR, SSM, STS (assume the `cdk-*` roles)
- `resume-analyzer-bedrock-2.json` — ECS, EC2, ELB, IAM, CloudFront (distribution, origin access control, invalidation and the SPA rewrite function), CloudWatch Logs
- `resume-analyzer-bedrock-3.json` — Bedrock: invoke on the inference profile and its routed models, plus read-only inspect actions. Cognito: create, update and delete the user pool, app client and groups (`CognitoDeploy`), and the three calls to make the first admin (`CognitoFirstAdmin`, drop it if another user does that). DynamoDB point-in-time recovery calls (`DynamoDBBackups`)

> The Cognito actions are on `*` because pool creation cannot be limited to one resource. Tighten them to the pool ARN once the pool exists if you want a stricter policy. These files are samples, so check them against your own account rules before attaching.

Create each file as a managed policy (AWS Console → IAM → Policies → Create policy → JSON; a managed policy is limited to 6,144 characters, which is why the permissions are split) and attach all three to the user (IAM → Users → Add permissions → Attach policies directly).


## Author

**Sanjay Patoliya**

AWS Certified DevOps Engineer – Professional · [View credential](https://www.credly.com/badges/0033135c-d9c8-4e74-9166-fb279d5b8459)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
