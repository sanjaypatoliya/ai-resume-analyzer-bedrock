# Frontend — React

React 18 + TypeScript + Vite + TailwindCSS single-page application. Communicates with the FastAPI backend via Axios and TanStack Query.

<a href="https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f"><img src="../assets/aws-certified-genai-developer-professional.png" alt="AWS Certified Generative AI Developer – Professional" width="100" align="left"></a>

**Built by Sanjay Patoliya**<br>
AWS Certified Generative AI Developer – Professional<br>
[View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

<br clear="left">

---

## Pages

Every page except Login needs a signed-in user. Signed-out visitors are sent to `/login`.

| Page | Route | Who | Description |
|---|---|---|---|
| Login | `/login` | Anyone | Sign in with a Cognito account. There is no sign-up: an admin creates accounts. |
| Jobs | `/` | Admin, recruiter | Create jobs. A recruiter sees their own jobs, an admin sees all. |
| Job | `/jobs/:jobId` | Admin, recruiter | Upload resume PDFs for one job, see candidates ranked by score, open the analysis, view the original resume PDF, delete a candidate or the job. |
| Users | `/admin/users` | Admin only | Reassign one user's jobs to another user, and preview or delete a user's data. |

A user who is in no Cognito group signs in but gets no access: the API answers 403 and the pages say so. The Users link in the header shows for admins only.

---

## Project Structure

```
frontend/
├── src/
│   ├── api/
│   │   ├── client.ts              # Axios instance (VITE_API_URL base), adds the Cognito token
│   │   ├── errors.ts              # Turns API errors into readable messages
│   │   └── s3Upload.ts            # Direct PDF upload to S3 with a presigned URL
│   ├── auth/
│   │   ├── AuthContext.tsx        # Sign-in state (Amplify v6, user pool only)
│   │   ├── ProtectedRoute.tsx     # ProtectedRoute and AdminRoute
│   │   ├── config.ts              # Reads the VITE_COGNITO_* settings
│   │   ├── errors.ts              # Sign-in error messages
│   │   └── useAuth.ts
│   ├── hooks/
│   │   ├── useJobs.ts             # Jobs list, create, update, delete
│   │   ├── useCandidates.ts       # One job, its ranked candidates, delete a candidate
│   │   ├── useCandidateUploads.ts # Upload, then analyze, several PDFs with a limit on parallel work
│   │   └── useUserAdmin.ts        # Reassign jobs, preview and delete user data
│   ├── lib/
│   │   └── limiter.ts             # Small concurrency limiter
│   ├── pages/
│   │   ├── LoginPage.tsx
│   │   ├── JobsPage.tsx
│   │   ├── JobPage.tsx
│   │   └── UsersPage.tsx
│   ├── types/
│   │   └── index.ts               # TypeScript interfaces
│   ├── App.tsx                    # Routes
│   ├── main.tsx
│   └── tests/                     # See Running Tests
├── .env.example
├── .env.production                # VITE_API_URL=/api/v1 (CloudFront routing)
├── index.html
├── vite.config.ts
└── package.json
```

---

## Local Setup

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

App runs at **http://localhost:5173**

> Make sure the backend is running at `http://localhost:8000` before testing locally.

To sign in you also need a Cognito user pool, so deploy the Auth stack first and fill in the two `VITE_COGNITO_*` values below. See [infrastructure/README.md](../infrastructure/README.md) for the stack and for creating the first admin.

---

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `VITE_API_URL` | Backend API base URL | `/api/v1` |
| `VITE_COGNITO_USER_POOL_ID` | Cognito user pool id, for example `us-east-1_AbCdEf123` | empty |
| `VITE_COGNITO_CLIENT_ID` | Cognito app client id | empty |

- **Local dev:** set `VITE_API_URL=http://localhost:8000/api/v1` in `.env`
- **Production:** uses `/api/v1` (relative path — CloudFront routes to ALB)
- **Cognito values:** take them from the Auth stack outputs `UserPoolId` and `UserPoolClientId`. They are public identifiers, not secrets, and they are built into the page. If either is empty or malformed, the app shows that sign-in is not set up instead of a login form.
- Vite reads these at build time, so rebuild after changing them.

---

## Security Notes

- Sign-in tokens are kept in the browser's `localStorage` by Amplify, and the app sets no Content-Security-Policy. A script injected into the page could read the tokens. This is a known limit; keep dependencies updated.
- The pages hide what a role cannot use, but the backend decides access on every request.

---

## Running Tests

```bash
cd frontend

# Run all tests
npm test

# Watch mode (re-runs on file save)
npm run test:watch

# With coverage report
npm run test:coverage
```

**Test coverage:**
- `npm run test:coverage` fails below **70%** (lines, functions, branches, statements)
- HTML report: open `coverage/index.html` in browser
- CI runs `npm test` and `npm run build`, not the coverage run

**Test structure (129 tests in 11 files):**
```
src/tests/
├── setup.ts
├── api/
│   ├── client.test.ts          (7 tests)
│   ├── errors.test.ts          (7 tests)
│   └── s3Upload.test.ts        (4 tests)
├── auth/
│   ├── AuthContext.test.tsx    (17 tests)
│   ├── ProtectedRoute.test.tsx (7 tests)
│   └── config.test.ts          (6 tests)
├── lib/
│   └── limiter.test.ts         (3 tests)
└── pages/
    ├── LoginPage.test.tsx      (13 tests)
    ├── JobsPage.test.tsx       (14 tests)
    ├── JobPage.test.tsx        (18 tests)
    └── UsersPage.test.tsx      (10 tests)
```

---

## Production Build

```bash
npm run build
```

Runs the TypeScript check, then Vite. Output goes to `dist/` — this is what CDK deploys to S3.


## Author

**Sanjay Patoliya**

AWS Certified Generative AI Developer – Professional · [View credential](https://www.credly.com/badges/07b72ea4-3385-4c09-9f64-a165cfe8000f)

- Email: hello@sanjaypatoliya.com
- LinkedIn: https://linkedin.com/in/sanjaykumar-patoliya-b234a287/
- GitHub: https://github.com/sanjaypatoliya
- Portfolio: https://sanjaypatoliya.com
