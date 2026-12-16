# Backend — FastAPI

Python 3.12 REST API using FastAPI. Orchestrates the full resume analysis pipeline: S3 upload → Textract OCR → Bedrock Converse (Claude) analysis → DynamoDB storage.

<a href="https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f"><img src="../assets/aws-certified-genai-developer-professional.png" alt="AWS Certified Generative AI Developer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified Generative AI Developer – Professional<br>
[View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

<br clear="left">

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/v1/upload` | Get presigned S3 URL to upload PDF |
| POST | `/api/v1/analyze` | Analyze resume against job description |
| GET | `/api/v1/history` | List recent analysis results |
| GET | `/api/v1/history/{id}` | Get a single result by ID |
| DELETE | `/api/v1/history/{id}` | Delete a result by ID |

### POST `/api/v1/upload`
**Request:**
```json
{ "file_name": "resume.pdf", "content_type": "application/pdf" }
```
**Response:**
```json
{
  "upload_url": "https://s3.amazonaws.com/...",
  "s3_key": "uploads/uuid/resume.pdf",
  "expires_in": 300
}
```

### POST `/api/v1/analyze`
**Request:**
```json
{
  "s3_key": "uploads/uuid/resume.pdf",
  "job_description": "We are looking for a Senior Python Developer..."
}
```
**Response:**
```json
{
  "id": "uuid",
  "overall_score": 78,
  "categories": [
    { "name": "Skills Match", "score": 85, "rationale": "Strong Python and AWS skills" },
    { "name": "Experience Level", "score": 70, "rationale": "5 years matches requirement" },
    { "name": "Education", "score": 90, "rationale": "Relevant CS degree" },
    { "name": "Keywords", "score": 75, "rationale": "Most keywords present" },
    { "name": "ATS Formatting", "score": 65, "rationale": "Some formatting improvements needed" }
  ],
  "skills": ["Python", "FastAPI", "AWS", "Docker"],
  "experience": [{ "title": "Senior Engineer", "company": "Acme", "duration": "2021-2024" }],
  "education": [{ "degree": "BS Computer Science", "institution": "State University", "year": "2018" }],
  "suggestions": [
    "Add quantifiable achievements to your experience section",
    "Include AWS certification names explicitly"
  ],
  "created_at": "2026-04-03T10:00:00Z",
  "file_name": "resume.pdf"
}
```

---

## Project Structure

```
backend/
├── app/
│   ├── main.py                  # FastAPI entry point, CORS config
│   ├── config.py                # Pydantic Settings (env vars)
│   ├── models/
│   │   ├── requests.py          # UploadRequest, AnalyzeRequest
│   │   └── responses.py         # UploadResponse, AnalysisResult, HistoryResponse
│   ├── routers/
│   │   ├── upload.py            # POST /api/v1/upload
│   │   ├── analyze.py           # POST /api/v1/analyze
│   │   └── history.py           # GET/DELETE /api/v1/history
│   └── services/
│       ├── s3_service.py        # Presigned URLs, PDF storage
│       ├── textract_service.py  # PDF text extraction
│       ├── bedrock_service.py   # Bedrock Converse (Claude) analysis
│       ├── dynamodb_service.py  # Results storage
│       └── analysis_service.py  # Orchestrates full pipeline
├── tests/
│   ├── conftest.py              # Shared fixtures (mock AWS, settings)
│   ├── models/                  # Request/response model tests
│   ├── services/                # Service logic tests
│   └── routers/                 # API endpoint tests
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
| `DYNAMODB_TABLE` | DynamoDB table name | No (default: resume-analyzer-results) |

No API key is needed for the model. Bedrock uses the same AWS credentials as S3 and Textract, and the profile or role needs `bedrock:InvokeModel` on the inference profile and its underlying models.

### Error responses from `POST /api/v1/analyze`

| Status | When |
|---|---|
| 404 | The PDF is not in S3 |
| 422 | Invalid request, text extraction failed, or the model answer was invalid after one retry |
| 503 | Bedrock is throttling (with a `Retry-After` header) or unreachable |
| 504 | Bedrock timed out |
| 500 | Any other Bedrock failure, such as access denied. The detail is always a generic message |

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
pytest tests/models/ -v
```

Tests use `moto` to mock AWS — no real AWS credentials needed.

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
