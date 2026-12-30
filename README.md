# AI Resume Analyzer

Create a job, upload resume PDFs for it — AWS Textract extracts the text, Claude scores each resume against the job description and the candidates are ranked by score. Recruiters and admins sign in with Cognito.

<a href="https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f"><img src="assets/aws-certified-genai-developer-professional.png" alt="AWS Certified Generative AI Developer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified Generative AI Developer – Professional<br>
[View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

<br clear="left">

---

> [!WARNING]
> **Read this before you deploy.** This is a demo, not a finished product.
>
> - **Sign-in is required, but nothing has been audited.** Accounts are created by an admin (no sign-up). Users are in the group `admin` or `recruiter`; a user in no group gets no access. The access rules have unit tests but have not been tested against a real deployment or reviewed by a third party.
> - **It costs money.** Each analysis calls Textract and Bedrock, and the stack has fixed monthly costs (NAT gateway, load balancer, Fargate) even when nobody uses it. Run `make destroy` when you are done.
> - **Resumes are personal data.** Uploaded files and results are stored in S3 and DynamoDB. Do not use real resumes you are not allowed to process, and do not share the deployed URL. See [Your data](#your-data).
> - **The score is decision support only.** It is not a hiring decision.

---

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="assets/signin.png" alt="Sign-in page"><br><sub>Sign in. Accounts are created by an admin, so there is no public sign-up.</sub></td>
    <td width="50%"><img src="assets/job-description.png" alt="Job description tab"><br><sub>A job with its description and candidate count.</sub></td>
  </tr>
</table>

![Candidates ranked by match score](assets/candidates.png)
*Candidates ranked by match score, with View resume and Delete.*

![Candidate details](assets/details.png)
*Show details: scores with reasons, skills, experience and education for one candidate. The names and resumes are made up.*

---

## Architecture

```
Browser ── sign in ──► Cognito user pool (groups: admin, recruiter)
  │
  ▼
CloudFront (HTTPS)
  ├── /* ──────────────► S3 (React static files)
  └── /api/v1/* ───────► ALB
                           │
                           ▼
                      ECS Fargate (FastAPI, checks the Cognito token and role)
                           │
        ┌──────────────────┼──────────────────────┐
        ▼                  ▼                      ▼
   S3 — resume PDFs   Textract — extract     DynamoDB — jobs and
   (browser uploads   text (OCR)             candidates (score,
   with a presigned          │               analysis)
   URL)                      ▼
                      Bedrock (Claude, Converse API) — score
```

The browser uploads each PDF straight to S3, then asks the API to analyse it. The API reads the file, runs Textract and Bedrock, and saves the result on the candidate row.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18 + TypeScript + Vite + TailwindCSS |
| Backend | FastAPI (Python 3.12) |
| AI | AWS Bedrock Converse — Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6` inference profile) |
| OCR | AWS Textract |
| Auth | Amazon Cognito (user pool, groups `admin` and `recruiter`) |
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
| Amazon Cognito | Sign-in, groups `admin` and `recruiter`, no self sign-up |
| Amazon DynamoDB | Jobs table and candidates table (scores and analysis). A third results table from v1 is still created but no longer used |
| AWS Textract | Extract text from resume PDFs |
| Amazon Bedrock | Claude Sonnet 4.6 analysis through the Converse API |
| Amazon ECR | Docker image registry |
| Amazon VPC + NAT Gateway | Private network with internet access |
| AWS CDK (Python) | Infrastructure as Code |

---

## Features

- Sign in with Cognito; roles `admin` and `recruiter`
- Create jobs with a job description; a recruiter sees their own jobs, an admin sees all
- Upload several resume PDFs per job (direct to S3)
- AI scores each resume (0–100) across 5 categories, with skills, experience and education
- Candidates ranked by score on the job page
- Delete a candidate (and their file), or a whole job
- Admin users page: move one user's jobs to another user, preview and delete a user's data

---

## Project Structure

```
ai-resume-analyzer-bedrock/
├── .github/          # GitHub Actions (tests on pull requests, weekly traffic snapshot)
├── assets/           # Images used in this README
├── backend/          # FastAPI Python backend
├── frontend/         # React TypeScript frontend
├── infrastructure/   # AWS CDK Python stacks
└── Makefile          # Deploy and test commands
```

## Sub-READMEs

- [Backend →](backend/README.md) — API routes and roles, local setup, testing
- [Frontend →](frontend/README.md) — Pages, sign-in setup, local setup, testing
- [Infrastructure →](infrastructure/README.md) — AWS architecture, CDK stacks, deploy guide, first admin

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

Signing in needs a real Cognito user pool, so there is no fully local login. Deploy the Auth stack first (see below), then put its two outputs in `backend/.env` (see `.env.example`) and in `frontend/.env` as `VITE_COGNITO_USER_POOL_ID` and `VITE_COGNITO_CLIENT_ID`. Without them the app says sign-in is not set up.

### Deploy to AWS

One-time setup, from the repo root. `make deploy` runs the backend and frontend tests before it deploys, so it needs all three:

```bash
# Backend tests
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
deactivate
cd ..

# Frontend tests and build
cd frontend
npm install
cd ..

# CDK (the deploy itself)
cd infrastructure
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
deactivate
cd ..
```

The deploying AWS user needs the three sample policies in `infrastructure/` (`resume-analyzer-bedrock-1.json` to `-3.json`; see [infrastructure/README.md](infrastructure/README.md)). They cover Cognito, the jobs and candidates tables and the DynamoDB backup calls. Check them against your own account rules before attaching.

Then start Docker (CDK builds the backend image) and follow this order. Run `cdk` commands from `infrastructure/` with the virtual environment active **and** on the PATH, otherwise the CDK app cannot find its Python packages:

```bash
cd infrastructure
source .venv/bin/activate
export PATH=$PWD/.venv/bin:$PATH   # only affects this terminal window
```

1. **Look before you deploy.** `cdk diff -c env=bedrock` shows what will change. On a first deploy every stack shows as new.
2. **Deploy the Auth stack alone** and note its outputs `UserPoolId` and `UserPoolClientId`:
   ```bash
   cdk deploy ResumeParser-Auth-bedrock -c env=bedrock
   cd ..
   ```
3. **Copy the two ids into `frontend/.env`** (`VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`). The build bakes them in. Leave `VITE_API_URL` unset (or commented out) in that file for a deploy: the CloudFront build uses the relative `/api/v1` path. If you also run the backend on your machine, put the same ids in `backend/.env`.
4. **Run the full deploy:**
   ```bash
   make deploy
   ```
   This runs all tests first. Deployment stops if any test fails. For a change in the frontend only, `make deploy-frontend` tests, builds and deploys just the Frontend stack.
5. **Create the first admin** (and any recruiters later, with `ROLE=recruiter`):
   ```bash
   make create-user email=you@example.com ROLE=admin
   ```
   Cognito emails a temporary password. Sign in on the CloudFront URL (the `FrontendUrl` output of the Frontend stack) and choose a new one. "Forgot password?" on the sign-in page resets it later. Details, and the by-hand AWS CLI alternative, are in [infrastructure/README.md](infrastructure/README.md).

If the Cognito ids ever change (for example after deleting and recreating the user pool), update `frontend/.env` and redeploy the frontend, or sign-in fails with the old ids.

### Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Sign-in says it is not set up, or sign-in always fails | The build has missing or old Cognito ids. Fix `frontend/.env`, then `make deploy-frontend`. |
| Redeploy fails with `NAME_CONFLICT` or "already exists" | With a non-`dev` env the bucket, tables and user pool are kept on destroy. Delete the leftovers by hand (see [infrastructure/README.md](infrastructure/README.md)) or deploy a different `DEPLOY_ENV`. |
| `cdk` cannot find Python modules | Activate `infrastructure/.venv` and run the `export PATH=...` line above in the same terminal. |
| CloudFront returns 403 on a brand-new AWS account | The account can be blocked from creating distributions until AWS verifies it. Open an AWS Support case (Account and billing). |
| The reset-password email does not arrive | Check spam. The built-in Cognito sender sends from a generic address and is limited to about 50 emails a day. |

---

## Makefile Commands

| Command | Description |
|---|---|
| `make test` | Run backend + frontend tests |
| `make test-infra` | Run infrastructure (CDK) tests |
| `make test-backend` | Run backend tests only |
| `make test-frontend` | Run frontend tests only |
| `make build` | Build frontend for production |
| `make deploy` | Test → Build → Deploy to AWS (env `bedrock`; override with `DEPLOY_ENV=dev`) |
| `make deploy-frontend` | Frontend-only change: test and build the frontend, deploy only the Frontend stack (same env rules) |
| `make destroy` | Destroy all AWS stacks for the same env |
| `make create-user email=you@example.com ROLE=admin` | Create a user in the deployed Cognito pool and add them to a group (`ROLE=admin` or `ROLE=recruiter`) |

---

## Your data

Resumes are personal data. What this app does with them:

- **Where they go.** The PDF is stored in S3. Its text goes to Textract and then to Bedrock for scoring. The score and analysis are saved in DynamoDB.
- **How long they stay.** Nothing expires. Files and analyses are kept until the job, the candidate or the user's data is deleted.
- **Deleting.** Deleting a job removes its files and candidates. Deleting a candidate removes their file and row. An admin can delete all of one user's data from the Users page; it refuses while that user still has jobs, unless the admin chooses to delete them too, and it can preview the counts first. Deletes are permanent. In non-dev environments DynamoDB point-in-time recovery can restore deleted rows for 35 days.
- **Removing a person's account.** Delete the user's data first, then remove the Cognito account by hand. Check the user id before you delete.
- **Reassigning jobs.** The new owner id is not looked up in Cognito, so a typo moves jobs to an id nobody can sign in as.
- **Logs.** The app does not log resume text or file names. AWS keeps its own records (for example CloudTrail and Textract/Bedrock service logs), which this app does not manage.
- **The score.** It is decision support, not a hiring decision. A person must make that call.

---

## Support the project

- Star this repository if it helps you. It helps others find it.
- Tell me how you're using it. Open an issue or a discussion.
- Mention this project in your docs, blog posts or social media if you build something with it. This is welcome, not required.
- Report bugs, suggest improvements or open pull requests. For larger changes, please open an issue first.

## License

MIT


## Author

**Sanjay Patoliya**

AWS Certified Generative AI Developer – Professional · [View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
