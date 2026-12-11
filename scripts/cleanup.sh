#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: AWS_PROFILE=payment-lab $0 <aws-region>" >&2
  exit 2
fi

REGION="$1"
BOOTSTRAP_STACK="payment-artifacts-bootstrap"
CONFIRMATION="DELETE-PAYMENT-LAB-RESOURCES"

for cmd in aws python3; do
  command -v "$cmd" >/dev/null || {
    echo "Missing required command: $cmd" >&2
    exit 1
  }
done

echo "===== AWS IDENTITY ====="
IDENTITY="$(aws sts get-caller-identity \
  --region "$REGION" --output json)"

ACCOUNT="$(python3 -c \
  'import json,sys; print(json.load(sys.stdin)["Account"])' \
  <<< "$IDENTITY")"

ARN="$(python3 -c \
  'import json,sys; print(json.load(sys.stdin)["Arn"])' \
  <<< "$IDENTITY")"

echo "Account: $ACCOUNT"
echo "Identity: $ARN"
echo "Region: $REGION"

echo
echo "WARNING: This script deletes the payment-processing lab."
echo "It does not delete unrelated AWS resources."

read -r -p "Type ${CONFIRMATION} to continue: " ANSWER

if [[ "$ANSWER" != "$CONFIRMATION" ]]; then
  echo "Cleanup cancelled."
  exit 0
fi

# Load stack names from the same configuration used by deploy.sh.
CONFIG_STACKS="$(python3 - <<'PY'
import json
from pathlib import Path

for env in ("dev", "staging", "prod"):
    path = Path("config") / f"{env}.json"
    if path.exists():
        data = json.loads(path.read_text())
        stack = data.get("stackName")
        if not stack:
            raise SystemExit(f"Missing stackName in {path}")
        print(stack)
PY
)"

APP_STACKS=("payment-dev" "payment-staging" "payment-prod")

while IFS= read -r stack; do
  [[ -z "$stack" ]] && continue
  case " ${APP_STACKS[*]} " in
    *" ${stack} "*) ;;
    *) APP_STACKS+=("$stack") ;;
  esac
done <<< "$CONFIG_STACKS"

# Return 1 only when a stack genuinely does not exist.
describe_stack() {
  local name="$1"
  local response

  if response="$(aws cloudformation describe-stacks \
    --stack-name "$name" \
    --region "$REGION" --output json 2>&1)"; then
    printf '%s\n' "$response"
  else
    if [[ "$response" == *"does not exist"* ]]; then
      return 1
    fi
    echo "$response" >&2
    return 2
  fi
}

delete_stack() {
  local name="$1"
  local stack_json status rc

  if stack_json="$(describe_stack "$name")"; then
    :
  else
    rc=$?
    if [[ "$rc" -eq 1 ]]; then
      echo "Stack not found: $name"
      return 0
    fi
    return "$rc"
  fi

  status="$(python3 -c \
    'import json,sys; print(json.load(sys.stdin)["Stacks"][0]["StackStatus"])' \
    <<< "$stack_json")"

  if [[ "$status" == "DELETE_COMPLETE" ]]; then
    echo "Already deleted: $name"
    return 0
  fi

  if [[ "$status" != "DELETE_IN_PROGRESS" ]]; then
    echo "Deleting stack: $name ($status)"
    aws cloudformation delete-stack \
      --stack-name "$name" --region "$REGION"
  else
    echo "Deletion already in progress: $name"
  fi

  aws cloudformation wait stack-delete-complete \
    --stack-name "$name" --region "$REGION"

  echo "Deleted: $name"
}

# Capture KMS identifiers before application stacks disappear.
KMS_KEYS=()

for stack in "${APP_STACKS[@]}"; do
  if stack_json="$(describe_stack "$stack")"; then
    key_arn="$(python3 -c '
import json,sys
data=json.load(sys.stdin)
for output in data["Stacks"][0].get("Outputs", []):
    if output["OutputKey"] == "KmsKeyArn":
        print(output["OutputValue"])
' <<< "$stack_json")"

    if [[ -n "$key_arn" ]]; then
      KMS_KEYS+=("$key_arn")
    fi
  else
    rc=$?
    if [[ "$rc" -ne 1 ]]; then
      exit "$rc"
    fi
  fi
done

echo
echo "===== APPLICATION STACKS ====="

for stack in "${APP_STACKS[@]}"; do
  delete_stack "$stack"
done

echo
echo "===== BOOTSTRAP STACK ====="

if bootstrap_json="$(describe_stack "$BOOTSTRAP_STACK")"; then
  :
else
  echo "Bootstrap stack not found."
  echo "Cannot discover its bucket names safely."
  echo "Inspect S3 manually before considering cleanup complete."
  exit 1
fi

BUCKETS="$(python3 -c '
import json,sys
data=json.load(sys.stdin)
outputs={x["OutputKey"]:x["OutputValue"]
         for x in data["Stacks"][0].get("Outputs",[])}
print(outputs.get("ArtifactBucketName",""))
print(outputs.get("AccessLogsBucketName",""))
' <<< "$bootstrap_json")"

ARTIFACT_BUCKET="$(printf '%s\n' "$BUCKETS" | sed -n '1p')"
LOGS_BUCKET="$(printf '%s\n' "$BUCKETS" | sed -n '2p')"

if [[ -z "$ARTIFACT_BUCKET" || -z "$LOGS_BUCKET" ]]; then
  echo "Could not discover both bucket names. Aborting." >&2
  exit 1
fi

echo "Artifact bucket: $ARTIFACT_BUCKET"
echo "Logging bucket: $LOGS_BUCKET"

# Disable logging before emptying the destination.
aws s3api put-bucket-logging \
  --bucket "$ARTIFACT_BUCKET" \
  --bucket-logging-status '{}' \
  --region "$REGION"

# Empty all versions, delete markers and incomplete uploads.
empty_bucket() {
  local bucket="$1"

  echo "Emptying versioned bucket: $bucket"

  python3 - "$bucket" "$REGION" <<'PY'
import json
import os
import subprocess
import sys
import tempfile

bucket, region = sys.argv[1:3]

def call(args):
    result = subprocess.run(
        ["aws", "s3api", *args, "--region", region],
        capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result

def call_json(args):
    result = call(args + ["--output", "json"])
    return json.loads(result.stdout or "{}")

# Abort incomplete multipart uploads.
uploads = call_json([
    "list-multipart-uploads", "--bucket", bucket
]).get("Uploads") or []

for upload in uploads:
    call([
        "abort-multipart-upload",
        "--bucket", bucket,
        "--key", upload["Key"],
        "--upload-id", upload["UploadId"]
    ])

print(f"Aborted {len(uploads)} incomplete multipart uploads.")

# Repeat listing because new log objects may arrive during cleanup.
for attempt in range(10):
    data = call_json([
        "list-object-versions", "--bucket", bucket
    ])

    objects = []

    for version in data.get("Versions") or []:
        objects.append({
            "Key": version["Key"],
            "VersionId": version["VersionId"]
        })

    for marker in data.get("DeleteMarkers") or []:
        objects.append({
            "Key": marker["Key"],
            "VersionId": marker["VersionId"]
        })

    if not objects:
        print(f"Bucket is empty: {bucket}")
        break

    for offset in range(0, len(objects), 1000):
        payload = {
            "Bucket": bucket,
            "Delete": {
                "Objects": objects[offset:offset + 1000],
                "Quiet": True
            }
        }

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", delete=False
            ) as temp:
                json.dump(payload, temp)
                temp_path = temp.name

            result = call([
                "delete-objects",
                "--cli-input-json", f"file://{temp_path}",
                "--output", "json"
            ])

            response = json.loads(result.stdout or "{}")
            if response.get("Errors"):
                raise RuntimeError(json.dumps(response["Errors"]))
        finally:
            if temp_path and os.path.exists(temp_path):
                os.unlink(temp_path)

    print(f"Deleted {len(objects)} object versions.")

else:
    raise RuntimeError(
        f"Bucket still contains objects after 10 cleanup passes: {bucket}"
    )
PY
}

empty_bucket "$ARTIFACT_BUCKET"

# Allow outstanding S3 access logs to arrive.
echo "Waiting 30 seconds for outstanding access logs..."
sleep 30

empty_bucket "$LOGS_BUCKET"

echo "Waiting another 30 seconds for outstanding access logs..."
sleep 30

empty_bucket "$LOGS_BUCKET"

echo
echo "===== DELETE BOOTSTRAP ====="

delete_stack "$BOOTSTRAP_STACK"

echo
echo "===== VERIFY S3 BUCKETS ====="

for bucket in "$ARTIFACT_BUCKET" "$LOGS_BUCKET"; do
  remaining="$(aws s3api list-buckets --region "$REGION" \
    --query "Buckets[?Name=='${bucket}'].Name | [0]" \
    --output text)"

  if [[ "$remaining" != "None" && -n "$remaining" ]]; then
    echo "ERROR: Bucket still exists: $bucket" >&2
    exit 1
  fi

  echo "Verified deleted: $bucket"
done

echo
echo "===== VERIFY KMS KEYS ====="

for key in "${KMS_KEYS[@]}"; do
  state="$(aws kms describe-key \
    --key-id "$key" --region "$REGION" \
    --query 'KeyMetadata.KeyState' --output text)"

  if [[ "$state" == "PendingDeletion" ]]; then
    echo "KMS key scheduled for deletion: $key"
  else
    echo "WARNING: Unexpected KMS key state: $state ($key)"
  fi
done

echo
echo "===== CLEANUP FINISHED ====="
echo "Check AWS CloudFormation, S3, KMS and CloudWatch."
echo "Also inspect any separately created GitHub OIDC IAM roles."
echo "Review AWS Billing after usage data has updated."
