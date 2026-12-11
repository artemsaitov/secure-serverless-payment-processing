#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "Usage: $0 <dev|staging|prod> <aws-region> <artifact-bucket>" >&2
  exit 2
fi

ENVIRONMENT="$1"
AWS_REGION="$2"
ARTIFACT_BUCKET="$3"
CONFIG="config/${ENVIRONMENT}.json"

if [[ ! -f "$CONFIG" ]]; then
  echo "Unknown environment: ${ENVIRONMENT}" >&2
  exit 2
fi

STACK_NAME="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["stackName"])' "$CONFIG")"
LOG_RETENTION="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["logRetentionDays"])' "$CONFIG")"
PITR="$(python -c 'import json,sys; print(str(json.load(open(sys.argv[1])).get("enablePointInTimeRecovery", False)).lower())' "$CONFIG")"
REVISION="$(git rev-parse --short=12 HEAD 2>/dev/null || date -u +%Y%m%d%H%M%S)"
API_KEY="artifacts/${REVISION}/api.zip"
WORKER_KEY="artifacts/${REVISION}/worker.zip"

mkdir -p build
(cd src/api && zip -q "../../build/api.zip" handler.py)
(cd src/worker && zip -q "../../build/worker.zip" handler.py)

aws s3 cp build/api.zip "s3://${ARTIFACT_BUCKET}/${API_KEY}" --region "$AWS_REGION"
aws s3 cp build/worker.zip "s3://${ARTIFACT_BUCKET}/${WORKER_KEY}" --region "$AWS_REGION"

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

aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$AWS_REGION" \
  --query 'Stacks[0].Outputs' --output table
