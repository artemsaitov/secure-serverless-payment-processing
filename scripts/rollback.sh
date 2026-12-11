#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 4 ]]; then
  echo "Usage: $0 <dev|staging|prod> <aws-region> <artifact-bucket> <git-sha-or-artifact-revision>" >&2
  exit 2
fi

ENVIRONMENT="$1"
AWS_REGION="$2"
ARTIFACT_BUCKET="$3"
REVISION="$4"
CONFIG="config/${ENVIRONMENT}.json"

if [[ ! -f "$CONFIG" ]]; then
  echo "Unknown environment: ${ENVIRONMENT}" >&2
  exit 2
fi

STACK_NAME="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["stackName"])' "$CONFIG")"
LOG_RETENTION="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["logRetentionDays"])' "$CONFIG")"
PITR="$(python -c 'import json,sys; print(str(json.load(open(sys.argv[1])).get("enablePointInTimeRecovery", False)).lower())' "$CONFIG")"
API_KEY="artifacts/${REVISION}/api.zip"
WORKER_KEY="artifacts/${REVISION}/worker.zip"

aws s3api head-object --bucket "$ARTIFACT_BUCKET" --key "$API_KEY" --region "$AWS_REGION" >/dev/null
aws s3api head-object --bucket "$ARTIFACT_BUCKET" --key "$WORKER_KEY" --region "$AWS_REGION" >/dev/null

aws cloudformation deploy \
  --template-file infra/payment-service.yaml \
  --stack-name "$STACK_NAME" \
  --region "$AWS_REGION" \
  --capabilities CAPABILITY_IAM \
  --no-fail-on-empty-changeset \
  --parameter-overrides \
    "Environment=${ENVIRONMENT}" \
    "ArtifactBucket=${ARTIFACT_BUCKET}" \
    "ApiCodeKey=${API_KEY}" \
    "WorkerCodeKey=${WORKER_KEY}" \
    "LogRetentionDays=${LOG_RETENTION}" \
    "EnablePointInTimeRecovery=${PITR}"
