SHELL := /bin/bash

# CDK env name (`-c env=...`). Stack and resource names include it. Override with `make deploy DEPLOY_ENV=dev`.
DEPLOY_ENV ?= bedrock

.PHONY: test-backend test-frontend test-infra test build deploy deploy-frontend destroy create-admin

test-backend:
	@echo "Running backend tests..."
	@cd backend && source .venv/bin/activate && python3 -m pytest --tb=short -q
	@echo "Backend tests passed."

test-frontend:
	@echo "Running frontend tests..."
	@cd frontend && npm run test -- --run
	@echo "Frontend tests passed."

test-infra:
	@echo "Running infrastructure tests..."
	@cd infrastructure && source .venv/bin/activate && python3 -m pytest --tb=short -q
	@echo "Infrastructure tests passed."

test: test-backend test-frontend

build:
	@echo "Building frontend..."
	@cd frontend && npm run build
	@echo "Frontend build complete."

deploy: test build
	@echo "All tests passed. Deploying..."
	@cd infrastructure && source .venv/bin/activate && cdk deploy --all -c env=$(DEPLOY_ENV)
	@echo "Deployment complete."

# Frontend-only change: test and build the frontend, then deploy just the Frontend stack.
deploy-frontend: test-frontend build
	@echo "Deploying the Frontend stack only..."
	@cd infrastructure && source .venv/bin/activate && cdk deploy ResumeParser-Frontend-$(DEPLOY_ENV) --exclusively -c env=$(DEPLOY_ENV)
	@echo "Frontend deployment complete."

destroy:
	@echo "Destroying all AWS stacks..."
	@cd infrastructure && source .venv/bin/activate && cdk destroy --all -c env=$(DEPLOY_ENV)
	@echo "All stacks destroyed."

# First admin for the deployed Auth stack. Usage: make create-admin ADMIN_EMAIL=you@example.com
create-admin:
	@test -n "$(ADMIN_EMAIL)" || { echo "ADMIN_EMAIL is not set. Run: make create-admin ADMIN_EMAIL=you@example.com"; exit 1; }
	@ADMIN_EMAIL="$(ADMIN_EMAIL)" DEPLOY_ENV="$(DEPLOY_ENV)" ./scripts/create_admin.sh
