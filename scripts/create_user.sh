#!/usr/bin/env bash
# Create a user in the Cognito pool of the deployed Auth stack and put them in a group.
# Usage: USER_EMAIL=you@example.com ROLE=admin|recruiter DEPLOY_ENV=bedrock scripts/create_user.sh
# Safe to run twice: an existing user is left alone and re-adding to the group is a no-op.
# DRY_RUN=1 prints the AWS commands instead of running them.
set -euo pipefail

: "${DEPLOY_ENV:=bedrock}"
: "${AWS_PROFILE:=resume-analyzer-bedrock}"
: "${AWS_REGION:=us-east-1}"
export AWS_PROFILE AWS_REGION AWS_PAGER=""

if [[ -z "${USER_EMAIL:-}" ]]; then
  echo "email is not set. Run: make create-user email=you@example.com ROLE=admin" >&2
  exit 1
fi
if [[ "${ROLE:-}" != "admin" && "${ROLE:-}" != "recruiter" ]]; then
  echo "ROLE must be admin or recruiter. Run: make create-user email=you@example.com ROLE=recruiter" >&2
  exit 1
fi

STACK="ResumeParser-Auth-${DEPLOY_ENV}"
DRY_RUN="${DRY_RUN:-0}"

aws_run() {
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "[dry-run] aws $*" >&2
    return 0
  fi
  aws "$@"
}

if [[ "$DRY_RUN" == "1" ]]; then
  POOL_ID="${DRY_RUN_POOL_ID:-us-east-1_EXAMPLE}"
  echo "[dry-run] aws cloudformation describe-stacks --stack-name $STACK (pool id taken from DRY_RUN_POOL_ID)" >&2
else
  POOL_ID=$(aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='UserPoolId'].OutputValue" --output text 2>/dev/null || true)
  if [[ -z "$POOL_ID" || "$POOL_ID" == "None" ]]; then
    echo "Could not read UserPoolId from stack $STACK. Is the Auth stack deployed for env '$DEPLOY_ENV'?" >&2
    exit 1
  fi
fi

# Does the user already exist? (DRY_RUN_USER_EXISTS=1 simulates it in dry-run mode.)
if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] aws cognito-idp admin-get-user --user-pool-id $POOL_ID --username <email>" >&2
  EXISTS="${DRY_RUN_USER_EXISTS:-0}"
elif aws cognito-idp admin-get-user --user-pool-id "$POOL_ID" --username "$USER_EMAIL" >/dev/null 2>&1; then
  EXISTS=1
else
  EXISTS=0
fi

if [[ "$EXISTS" == "1" ]]; then
  echo "User already exists in pool $POOL_ID. Skipping create."
else
  aws_run cognito-idp admin-create-user --user-pool-id "$POOL_ID" --username "$USER_EMAIL" \
    --user-attributes "Name=email,Value=$USER_EMAIL" "Name=email_verified,Value=true" >/dev/null
  echo "User created. Cognito emails a temporary password to the address."
fi

# Adding a user who is already in the group is a no-op in Cognito, so this is safe to repeat.
aws_run cognito-idp admin-add-user-to-group --user-pool-id "$POOL_ID" --username "$USER_EMAIL" --group-name "$ROLE"
echo "User is in the $ROLE group."
