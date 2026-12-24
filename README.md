# AI Resume Analyzer

Upload a resume PDF and a job description — AWS Textract extracts the text, Claude AI scores the match and suggests specific improvements.

<a href="https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f"><img src="assets/aws-certified-genai-developer-professional.png" alt="AWS Certified Generative AI Developer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified Generative AI Developer – Professional<br>
[View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

<br clear="left">

---

> [!WARNING]
> **Read this before you deploy.** This is a demo, not a finished product.
>
> - **No login.** Anyone who can reach the app can upload resumes and run analyses. The API endpoints are open.
> - **It costs money.** Each analysis calls Textract and Bedrock, and the stack has fixed monthly costs (NAT gateway, load balancer, Fargate) even when nobody uses it. Run `make destroy` when you are done.
> - **Resumes are personal data.** Uploaded files and results are stored in S3 and DynamoDB. Do not use real resumes you are not allowed to process, and do not share the deployed URL.
> - **The score is decision support only.** It is not a hiring decision.

---

## Architecture

```
Browser
  │
  ▼
CloudFront (HTTPS)
  ├── /* ──────────────► S3 (React static files)
  └── /api/v1/* ───────► ALB
                           │
                           ▼
                      ECS Fargate (FastAPI)
                           │
                           ▼
                      S3 — fetch uploaded PDF
                           │
                           ▼
                      Textract — extract text (OCR)
                           │
                           ▼
                      AWS Bedrock (Claude, Converse API) — score + suggestions
                           │
                           ▼
                      DynamoDB — save result
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18 + TypeScript + Vite + TailwindCSS |
| Backend | FastAPI (Python 3.12) |
| AI | AWS Bedrock Converse — Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6` inference profile) |
| OCR | AWS Textract |
| Storage | Amazon S3 + DynamoDB |
| Hosting | ECS Fargate + ALB + CloudFront |
| IaC | AWS CDK (Python) |

---

## AWS Services Used

| Service | Purpose |
|---|---|
| Amazon ECS Fargate | Serverless container hosting for FastAPI |
| Application Load Balancer | Routes traffic to ECS tasks |
| Amazon CloudFront | CDN + HTTPS termination |
| Amazon S3 | Resume PDF storage + React static hosting |
| Amazon DynamoDB | Analysis results and history |
| AWS Textract | Extract text from resume PDFs |
| Amazon Bedrock | Claude Sonnet 4.6 analysis through the Converse API |
| Amazon ECR | Docker image registry |
| Amazon VPC + NAT Gateway | Private network with internet access |
| AWS CDK (Python) | Infrastructure as Code |

---

## Features

- Upload resume PDF via drag-and-drop
- Paste any job description
- AI scores resume match (0–100) across 5 categories
- Extracted skills, experience, and education
- Specific improvement suggestions
- Analysis history with View and Delete per record

---

## Project Structure

```
ai-resume-analyzer-bedrock/
├── .github/          # GitHub Actions (weekly traffic snapshot)
├── assets/           # Images used in this README
├── backend/          # FastAPI Python backend
├── frontend/         # React TypeScript frontend
├── infrastructure/   # AWS CDK Python stacks
└── Makefile          # Deploy and test commands
```

## Sub-READMEs

- [Backend →](backend/README.md) — API endpoints, local setup, testing
- [Frontend →](frontend/README.md) — Pages, local setup, testing
- [Infrastructure →](infrastructure/README.md) — AWS architecture, CDK stacks, deploy guide

---

## Quick Start

### Prerequisites

| Tool | Version |
|---|---|
| Python | 3.12+ |
| Node.js | 20+ |
| AWS CLI | v2 |
| AWS CDK CLI | latest (`npm install -g aws-cdk`) |

### Run Locally

```bash
# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in your values
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

App runs at **http://localhost:5173**

### Deploy to AWS

One-time setup, from the repo root (`make deploy` uses `infrastructure/.venv`):

```bash
cd infrastructure
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd ..
```

Then start Docker (CDK builds the backend image) and run:

```bash
make deploy
```

This runs all tests first — deployment stops if any test fails.

---

## Makefile Commands

| Command | Description |
|---|---|
| `make test` | Run backend + frontend tests |
| `make test-backend` | Run backend tests only |
| `make test-frontend` | Run frontend tests only |
| `make build` | Build frontend for production |
| `make deploy` | Test → Build → Deploy to AWS (env `bedrock`; override with `DEPLOY_ENV=dev`) |
| `make destroy` | Destroy all AWS stacks for the same env |

---

## License

MIT


## Author

**Sanjay Patoliya**

AWS Certified Generative AI Developer – Professional · [View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
