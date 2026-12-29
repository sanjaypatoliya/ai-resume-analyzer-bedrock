# Backend — FastAPI

Python 3.12 REST API using FastAPI. Handles login (Cognito tokens) and roles, and runs the resume pipeline per job: S3 upload → Textract OCR → Bedrock Converse (Claude) analysis → DynamoDB storage of the ranked candidates.

<a href="https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f"><img src="../assets/aws-certified-genai-developer-professional.png" alt="AWS Certified Generative AI Developer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified Generative AI Developer – Professional<br>
[View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

<br clear="left">

---

## API Endpoints

Every route except `/health` needs a Cognito access token: `Authorization: Bearer <access token>`. Without it the API answers 401. A user in no group gets 403. The `admin` group can use every route; `recruiter` can use the job routes, on their own jobs only. Interactive docs (with the exact schemas) are at `/docs`.

| Method | Endpoint | Who | Description |
|---|---|---|---|
| GET | `/health` | anyone | Health check |
| POST | `/api/v1/jobs` | recruiter, admin | Create a job (title and description) |
| GET | `/api/v1/jobs` | recruiter, admin | List jobs: your own, or all of them for an admin |
| GET | `/api/v1/jobs/{job_id}` | recruiter, admin | One job |
| PATCH | `/api/v1/jobs/{job_id}` | recruiter, admin | Change the title and/or description |
| DELETE | `/api/v1/jobs/{job_id}` | recruiter, admin | Delete the job, its candidates and its resume files (permanent) |
| POST | `/api/v1/jobs/{job_id}/upload` | recruiter, admin | Presigned S3 upload URLs for 1 to 10 PDF files |
| POST | `/api/v1/jobs/{job_id}/candidates` | recruiter, admin | Analyse one uploaded resume against the job and store the candidate |
| GET | `/api/v1/jobs/{job_id}/candidates` | recruiter, admin | The job's candidates, highest score first |
| GET | `/api/v1/jobs/{job_id}/candidates/{candidate_id}/resume` | recruiter, admin | A short-lived link (`{ "url": ... }`) that opens the resume PDF. 404 if the candidate or file is missing |
| DELETE | `/api/v1/jobs/{job_id}/candidates/{candidate_id}` | recruiter, admin | Delete one candidate and their resume file (permanent) |
| POST | `/api/v1/admin/users/{user_id}/reassign-jobs` | admin | Give all of a user's jobs to another user |
| DELETE | `/api/v1/admin/users/{user_id}/data` | admin | Delete a user's jobs, candidates and files (permanent) |

A job that does not exist, or that belongs to another recruiter, is a 404 for a recruiter. Admin routes use the user's Cognito `sub` (a UUID) as `user_id`.

### The resume flow

1. `POST /jobs/{job_id}/upload` with `{ "file_names": ["jane.pdf"] }` returns, for each file, an `upload_url`, the `upload_fields` to send with it, and the `s3_key`.
2. The browser posts the file to S3 directly (form fields first, the file last).
3. `POST /jobs/{job_id}/candidates` with `{ "s3_key": "..." }` extracts the text (Textract), scores it against the job (Bedrock) and stores the candidate. The key must be one this job's upload URLs produced. Sending the same key again returns the stored candidate.

Keys look like `uploads/{job_id}/{uuid}/{file}`. They do not contain the owner, so a job can change owner without any file moving.

A candidate holds the name and email when the resume has them (both can be `null`), `overall_score` (0 to 100), five `categories` (Skills Match, Experience Level, Education, Keywords, ATS Formatting, each with a score and a rationale), `skills`, `experience` and `education`.

### Admin routes

- `POST /admin/users/{user_id}/reassign-jobs` with `{ "new_owner_id": "<uuid>" }` moves every job of that user, with its candidates and files. It returns `{ "jobs": N }`, and `0` when called again. The new owner's id is not looked up in Cognito, so check it. The same user as the target is a 400.
- `DELETE /admin/users/{user_id}/data` removes a user's files, candidates and jobs and returns the counts. While the user still owns jobs it answers 409 and deletes nothing: reassign the jobs first, or pass `?delete_jobs=true`. `?dry_run=true` only reports what would be removed. The Cognito account is not touched.

### Error responses

| Status | When |
|---|---|
| 401 | No token, a bad or expired token, or login is not configured on the server |
| 403 | The user has no role for this route, or the S3 key does not belong to this job |
| 404 | The job or candidate does not exist (or is not yours), or the PDF is not in S3 |
| 409 | Admin delete while the user still owns jobs |
| 422 | Invalid input, text extraction failed, or the model answer was invalid after one retry |
| 503 | Bedrock is throttling (with a `Retry-After` header), unreachable, or the key set for token checks cannot be fetched |
| 504 | Bedrock timed out |
| 500 | Any other Bedrock failure, such as access denied. The detail is always a generic message |

---

## Project Structure

```
backend/
├── app/
│   ├── main.py                    # FastAPI entry point, CORS, router registration
│   ├── config.py                  # Pydantic Settings (env vars)
│   ├── auth.py                    # require_role(): token check and role check
│   ├── models/
│   │   ├── jobs.py                # JobCreate, JobUpdate, Job
│   │   ├── candidates.py          # upload and candidate models
│   │   ├── admin.py               # reassign and delete-user-data models
│   │   └── responses.py           # shared score, experience and education models
│   ├── routers/
│   │   ├── jobs.py                # /api/v1/jobs
│   │   ├── candidates.py          # upload, candidates (under /api/v1/jobs/{job_id})
│   │   └── admin.py               # /api/v1/admin
│   └── services/
│       ├── auth_service.py        # JWT checks against the Cognito keys
│       ├── jobs_service.py        # Jobs table
│       ├── candidates_service.py  # Candidates table
│       ├── analysis_service.py    # Textract text, then Bedrock analysis
│       ├── user_data_service.py   # Delete and reassign for jobs and users
│       ├── s3_service.py          # AWS client factory, presigned URLs
│       ├── textract_service.py    # PDF text extraction
│       ├── bedrock_service.py     # Bedrock Converse (Claude) analysis
│       └── dynamodb_service.py    # DynamoDB table helper
├── tests/
│   ├── conftest.py                # Shared fixtures (fake AWS credentials, settings)
│   ├── routers/                   # API endpoint tests
│   └── services/                  # Service logic tests
├── Dockerfile
├── requirements.txt
├── .env.example
└── pytest.ini
```

---

## Local Setup

**Step 1 — Create virtual environment:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
```

> Run `source .venv/bin/activate` every time you open a new terminal.

**Step 2 — Install dependencies:**
```bash
pip install -r requirements.txt
```

**Step 3 — Create environment file:**
```bash
cp .env.example .env
```

**Step 4 — Start the API:**
```bash
uvicorn app.main:app --reload --port 8000
```

- API: http://localhost:8000
- Swagger docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

---

## Environment Variables

| Variable | Description | Required |
|---|---|---|
| `APP_ENV` | `development` or `production` | No (default: development) |
| `AWS_REGION` | AWS region | No (default: us-east-1) |
| `AWS_PROFILE` | Named AWS CLI profile | One of these |
| `AWS_ACCESS_KEY_ID` | AWS access key | One of these |
| `AWS_SECRET_ACCESS_KEY` | AWS secret key | One of these |
| `S3_BUCKET` | S3 bucket name | Yes |
| `S3_PRESIGNED_URL_EXPIRY` | Presigned URL TTL in seconds | No (default: 300) |
| `BEDROCK_MODEL_ID` | Bedrock inference profile ID (the bare model ID does not work with Converse) | No (default: us.anthropic.claude-sonnet-4-6) |
| `BEDROCK_REGION` | Region for the Bedrock client | No (default: us-east-1) |
| `BEDROCK_MAX_TOKENS` | Max output tokens | No (default: 2000) |
| `BEDROCK_TEMPERATURE` | Sampling temperature | No (default: 0.1) |
| `BEDROCK_READ_TIMEOUT` | Read timeout in seconds | No (default: 60) |
| `BEDROCK_MAX_ATTEMPTS` | botocore retry attempts | No (default: 3) |
| `BEDROCK_USE_TOOL` | Force structured output with Converse tool use (`false` = prompt-and-parse only) | No (default: true) |
| `DYNAMODB_JOBS_TABLE` | Jobs table name (deployed: `resume-analyzer-jobs-<env>`) | Yes when deployed |
| `DYNAMODB_CANDIDATES_TABLE` | Candidates table name (deployed: `resume-analyzer-candidates-<env>`) | Yes when deployed |
| `DYNAMODB_TABLE` | Old results table from v1. Kept in the infrastructure but no longer used by the API | No |
| `COGNITO_USER_POOL_ID` | From the Auth stack output `UserPoolId`. Empty means every protected route answers 401 | Yes for login |
| `COGNITO_CLIENT_ID` | From the Auth stack output `UserPoolClientId` | Yes for login |
| `COGNITO_REGION` | Region of the user pool | No (default: us-east-1) |

No API key is needed for the model. Bedrock uses the same AWS credentials as S3 and Textract, and the profile or role needs `bedrock:InvokeModel` on the inference profile and its underlying models.

---

## Running Tests

```bash
cd backend
source .venv/bin/activate

# Run all tests with coverage
pytest

# Run specific folders
pytest tests/services/ -v
pytest tests/routers/ -v
```

Tests use `moto` to mock S3 and DynamoDB, and a stub for the Bedrock client (`moto` does not emulate Converse). No real AWS credentials are needed.

**Coverage:**
- Minimum threshold: **70%**
- HTML report: open `htmlcov/index.html` in browser


## Author

**Sanjay Patoliya**

AWS Certified Generative AI Developer – Professional · [View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
