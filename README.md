# Secure Serverless Payment Processing (CloudFormation)

A portfolio-grade AWS DevOps prototype demonstrating CloudFormation, API Gateway,
Cognito JWT authentication, Lambda, SQS + DLQ, DynamoDB, KMS, CloudWatch,
least-privilege execution roles, automated tests, security checks, and staged CI/CD.

> **Safety and compliance boundary:** This is a synthetic payment workflow. It does
> not collect, transmit, or store PAN, CVV, or other cardholder data, and it does not
> contact a payment processor or move money. Do not use it to process real payments.
> Encryption and security controls in this sample do not establish PCI DSS compliance.
> A real implementation needs a payment service provider's tokenization/hosted fields,
> threat modelling, formal PCI scope assessment, operational controls, and independent
> security review.

## Architecture

1. A client obtains a Cognito JWT and calls `POST /payments` or `GET /payments/{paymentId}` through API Gateway HTTP API.
2. The API Lambda validates an allow-listed request and requires `Idempotency-Key`.
3. A DynamoDB conditional write creates a `PENDING` record. Repeated keys with the
   same payload return the same payment ID; a changed payload returns HTTP 409.
4. Payment idempotency is scoped to the authenticated Cognito subject; the status endpoint only returns records owned by that subject.
5. SQS receives only the internal payment ID. It is encrypted with a customer-managed
   KMS key and has a redrive policy to an encrypted DLQ.
6. The worker Lambda consumes messages and conditionally advances the record to
   `SUCCEEDED`. Duplicate deliveries are safe for this simulator.
7. CloudWatch retains application/API logs and alarms on worker errors and DLQ depth.

For a real PSP integration, use the stable `paymentId` as the provider's idempotency
key. Do not assume a DynamoDB conditional write alone prevents duplicate external
charges. Add reconciliation for ambiguous PSP responses and a recoverable processing
state/lease strategy before integrating real side effects.

## Repository layout

```text
infra/
  bootstrap.yaml          # Versioned, private artifact bucket
  payment-service.yaml    # Main application infrastructure
src/
  api/handler.py          # Authenticated API Lambda
  worker/handler.py       # SQS worker Lambda
config/                   # Environment-specific settings
scripts/                  # Local deploy and validation helpers
tests/                    # Unit tests
.github/workflows/        # Build, test, scan, and environment promotion
ci/                       # OIDC role setup guidance
docs/                     # Interview notes and design decisions
```

## Prerequisites

- AWS account and AWS CLI v2 configured with a bootstrap identity.
- Python 3.12 and `zip` (the deploy scripts use Python for config parsing).
- An S3 bucket name that is globally unique in each AWS account/environment (the bucket must be in the same Region as the Lambda stack).
- GitHub repository with GitHub Actions OIDC enabled for AWS.

## 1. Create the artifact bucket

Choose a globally unique bucket name and deploy the bootstrap stack:

```bash
aws cloudformation deploy \
  --template-file infra/bootstrap.yaml \
  --stack-name payment-artifacts-bootstrap \
  --parameter-overrides ArtifactBucketName=YOUR-GLOBALLY-UNIQUE-BUCKET
```

The bucket is private, versioned, encrypted at rest, and denies non-TLS access.

## 2. Validate locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
./scripts/validate.sh
```

## 3. Deploy an environment

```bash
aws sts get-caller-identity
./scripts/deploy.sh dev us-east-1 YOUR-GLOBALLY-UNIQUE-BUCKET
```

Deploy `dev` first. The local deploy script packages each Lambda once per run, uploads
revision-keyed ZIPs, and deploys one environment. Staging and production are optional
promotions; use separate AWS accounts for stronger isolation when possible.

## 4. Create a test user and obtain a JWT

Read the `UserPoolId` and `UserPoolClientId` stack outputs, then create a user:

```bash
aws cognito-idp sign-up \
  --client-id YOUR_USER_POOL_CLIENT_ID \
  --username test@example.com \
  --password 'Replace-With-A-Strong-Password-123!'

aws cognito-idp admin-confirm-sign-up \
  --user-pool-id YOUR_USER_POOL_ID \
  --username test@example.com
```

Obtain a token (use a disposable development account; do not place credentials in
source control):

```bash
aws cognito-idp initiate-auth \
  --client-id YOUR_USER_POOL_CLIENT_ID \
  --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=test@example.com,PASSWORD='Replace-With-A-Strong-Password-123!'
```

If Cognito requires MFA or a password change, complete that challenge before using
the returned access token. The API JWT authorizer validates the user-pool issuer and
app-client audience. `GET /payments/{paymentId}` returns status only to the Cognito
subject that created the payment.

## 5. Submit a synthetic payment

```bash
curl -X POST "YOUR_API_ENDPOINT/payments" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: portfolio-order-0001" \
  -d '{"orderId":"order-123","amountMinor":1250,"currency":"USD"}'
```

Expected response: HTTP 202 with a `paymentId` and `PENDING` status. After the SQS
worker runs, the DynamoDB record should move to `SUCCEEDED`.

## 6. CI/CD promotion

The GitHub Actions workflow runs tests, `cfn-lint`, and Checkov on pushes to `main`.
Deployments are manual: choose `dev`, `staging`, or `prod` from the workflow dispatch
input. A staging promotion deploys dev and staging; a production promotion deploys
all three stages using the same packaged artifact in that workflow run. Each environment uploads those same ZIP bytes into its own
artifact bucket, which supports separate AWS accounts. Configure GitHub Environments named `development`, `staging`, and
`production`, each with its own `AWS_ROLE_ARN` secret and `AWS_REGION` and
`ARTIFACT_BUCKET` variables. Configure required reviewers on `production`.

See `ci/README.md` for OIDC trust conditions and the recommended separation between
the GitHub deploy role and the CloudFormation execution role. See
`docs/interview-notes.md` for architecture trade-offs and interview talking points. The workflow expects
those roles and the artifact bucket to be provisioned before its first run.

## Rollback strategy

- CloudFormation stack updates roll back failed changes where supported; review a change set before production promotion.
- Lambda ZIP objects are revision-keyed in the versioned artifact bucket, so a previous code artifact can be redeployed with `scripts/rollback.sh`.
- The GitHub workflow packages Lambda code once and promotes those exact ZIP bytes through the selected environments in one workflow run.
- DynamoDB point-in-time recovery is disabled for dev/staging and enabled only for the optional production demonstration. It can add cost.
- This project uses synthetic, disposable data. The DynamoDB table has `DeletionPolicy: Delete` and is removed with its stack. Do not copy that deletion policy into a real payment system without a proper data-retention and backup design.

## Cost and cleanup

The stack uses pay-per-request DynamoDB and low Lambda concurrency limits, but AWS resources still incur usage-based charges. A customer-managed KMS key currently costs USD 1 per key-month (prorated hourly), and each deployed environment creates its own key. CloudWatch logs/alarms, DynamoDB storage and optional PITR, API requests, Lambda execution, SQS requests, Cognito usage, and S3 artifact versions can also incur charges. There are no EC2 instances, RDS databases, NAT Gateways, or load balancers in this prototype.

Deploy development first. Pushes to `main` run validation only; deploy by manually running the workflow and choosing `dev`, `staging`, or `prod`. See `docs/COST-CONTROL-AND-CLEANUP.md` for pricing links, budget alerts, and the full teardown order. The versioned artifact bucket must be emptied, including noncurrent versions and delete markers, before its bootstrap stack can be deleted.

## GitHub and evidence

See `docs/GIT-AND-GITHUB.md` for local Git initialization, GitHub repository setup, branch strategy, and OIDC configuration. See `docs/SCREENSHOT-CHECKLIST.md` for the exact screenshots to capture at each milestone. Store only sanitized evidence in `docs/screenshots/`.
