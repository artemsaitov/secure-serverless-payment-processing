# Secure Serverless Payment Processing on AWS

A hands-on AWS Cloud Engineering and DevSecOps portfolio project implementing an authenticated, asynchronous **synthetic payment workflow** with CloudFormation, Python Lambda and progressive GitHub Actions CI/CD promotion.

**Validated:** development, staging and production-designated lab environments in `us-east-1`. All three environments were successfully deployed through the same pipeline; the final production promotion completed in **5 minutes 15 seconds** (application commit `fc7744e`).

> **Safety boundary:** This is a synthetic transaction simulator. It does not integrate with a payment service provider, move money or accept cardholder data. The implemented security controls do not establish PCI DSS compliance or readiness for real financial transactions.

## Architecture

![AWS Serverless Payment Architecture](docs/architecture/aws-payment-architecture.svg)

Each environment has its own application resources, including Cognito user pool, API, Lambda functions, DynamoDB table, queues and customer-managed KMS key. The lab shares an AWS account, artifact bucket and CloudFormation execution role.

### Payment lifecycle

1. A client authenticates through Cognito and submits a JWT-authenticated `POST /payments` request with an `Idempotency-Key` header.
2. The API validates an allow-listed payload and derives a payment ID from the authenticated subject and idempotency key. A conditional DynamoDB write creates a `PENDING` payment.
3. The API sends only the internal payment ID to SQS and returns HTTP `202`.
4. The worker processes the synthetic transaction and conditionally updates its state to `SUCCEEDED`. SQS redrive handles repeated message failures.
5. The client calls `GET /payments/{paymentId}` to retrieve its own payment status. Requests for another customer's payment return `404`.

Identical retries return the same payment ID; reusing a key with a changed payload returns `409`. Duplicate requests can enqueue another message; the worker's conditional update protects the simulator's state. This is not a guarantee of exactly-once delivery or exactly-once external charging.

## Security and reliability

| Control | Implementation |
| --- | --- |
| Authentication | Cognito JWT authorizer at API Gateway |
| Authorization | Payment ownership checked against the authenticated subject |
| Input validation | Allow-listed fields; positive integer minor-unit amounts; three uppercase currency letters |
| Idempotency | Subject-scoped payment IDs, request hash comparison and conditional writes |
| Encryption | Customer-managed KMS keys for application storage, queues and logs; private, versioned S3 artifact bucket |
| IAM | GitHub OIDC federation, environment-specific deployment roles, Lambda permissions boundary and scoped runtime roles |
| Observability | CloudWatch logs and alarms for API 5xx, worker errors and visible DLQ messages |
| Recovery | SQS redrive policy, CloudFormation rollback and production DynamoDB PITR |

Currency validation checks format, not membership in the ISO 4217 currency list. The API is designed for the documented synthetic payload only.

## CI/CD and environment promotion

The [GitHub Actions workflow](.github/workflows/deploy.yml) compiles Python, runs pytest, and validates the bootstrap and application templates with `cfn-lint` and Checkov. It packages the API and worker once per workflow run. Development uploads the ZIPs to S3; staging and production reuse those same object keys instead of uploading them again.

![Secure CI/CD Pipeline](docs/architecture/aws-payment-cicd.svg)

| Trigger or target | Development | Staging | Production |
| --- | --- | --- | --- |
| Push to `main` | Deploy | Skip | Skip |
| Manual `dev` | Deploy | Skip | Skip |
| Manual `staging` | Deploy | Deploy | Skip |
| Manual `prod` | Deploy | Deploy | Deploy |

The target is the release destination, not an isolated deployment selector. Failed prerequisite jobs block downstream promotion. Automated post-deployment smoke tests verify rejection of unauthenticated requests; authenticated end-to-end validation was performed separately during the lab.

| Environment | Stack | Log retention | DynamoDB PITR |
| --- | --- | ---: | --- |
| Development | `payment-dev` | 14 days | Off |
| Staging | `payment-staging` | 30 days | Off |
| Production lab | `payment-prod` | 90 days | Required; enabled (35-day setting) |

## Verified results

The following results were observed during the December 2026 lab, rather than inferred from the infrastructure configuration.

| Validation category | Successful checks |
| --- | ---: |
| Automated unit tests | 11 |
| Development live idempotency, negative-input/authentication and cross-user tests | 16 |
| IAM permission simulations | 17 |
| Staging end-to-end validation | 10 |
| Production end-to-end and configuration validation | 12 |
| **Total recorded checks** | **66** |

The total combines test assertions and policy simulations across environments; it is not a count of unique security controls or a penetration-test certification.

| Example synthetic payment | Outcome | Observed record creation-to-processing time |
| --- | --- | ---: |
| Development: USD 25.00 | `SUCCEEDED` | 21.56 s |
| Staging: USD 42.00 | `SUCCEEDED` | 21.62 s |
| Production: USD 99.00 | `SUCCEEDED` | 9.80 s |

These are individual observations, not load-test or latency benchmarks. Both staging and production reported zero approximate DLQ message counts and all three alarms in `OK` at their respective checks. Production PITR was verified as enabled; no actual restore or alarm activation test was performed.

### Engineering lessons

- **Application correctness:** A DynamoDB `Decimal` caused a JSON serialization failure on payment retrieval. Converting the integer minor-unit amount before serialization and adding a regression test resolved the failure.
- **Artifact promotion:** A staging S3 `AccessDenied` exposed redundant uploads. The workflow now reuses the development-uploaded artifacts, and staging/production deployment policies are managed in the OIDC template.
- **Infrastructure troubleshooting:** CloudFormation events identified a development-only `iam:GetRolePolicy` permission on the shared execution role. Scoped permissions were extended to the staging and production Lambda roles, verified through simulations, and the failed staging stack was recreated successfully.

## Repository layout

```text
.github/workflows/deploy.yml   # Build, validate and promote
infra/
  bootstrap.yaml               # Private versioned artifact bucket
  github-oidc.yaml              # OIDC provider and deployment roles
  lambda-permissions-boundary.yaml
  payment-service.yaml          # Application stack
src/api/handler.py             # API validation, authorization, idempotency
src/worker/handler.py          # Asynchronous synthetic processor
config/                        # Environment configuration
scripts/                       # Local deployment, validation, rollback, cleanup
tests/                         # API and worker unit tests
ci/                            # CI/CD setup guidance
docs/                          # Operational notes and evidence guidance
```

## Run locally and deploy

Prerequisites: AWS CLI v2 with a configured bootstrap identity, Python 3.12, `zip`, and a GitHub repository with Actions enabled.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
cfn-lint infra/bootstrap.yaml infra/payment-service.yaml infra/github-oidc.yaml infra/lambda-permissions-boundary.yaml
```

For a new AWS account, provision the artifact bucket, Lambda permissions boundary, OIDC provider and roles, and CloudFormation execution role before running the pipeline. Adapt the OIDC repository identity parameters and trust configuration to your own repository; do not reuse another repository's identity. The lab's development deployment policies and shared CloudFormation execution policy were configured separately from the committed templates. A fresh installation therefore still requires IAM bootstrap work; the templates alone are not a complete one-command setup.

Configure GitHub Environments named `development`, `staging` and `production`:

| Setting | Kind | Purpose |
| --- | --- | --- |
| `AWS_ROLE_ARN` | Secret | Environment-specific GitHub OIDC deployment role |
| `CLOUDFORMATION_EXECUTION_ROLE_ARN` | Secret | Designated CloudFormation service role |
| `AWS_REGION` | Variable | Deployment region |
| `ARTIFACT_BUCKET` | Variable | Shared artifact bucket for this same-account pipeline |

Restrict deployment branches and configure production approval rules where available. Reviewer approval was not established by the recorded tests. Start with `dev` in the `validate-and-promote` workflow. Review [CI setup notes](ci/README.md) and the actual workflow before deployment; older supporting notes may describe the original design rather than the final lab configuration.

### API example

Create a disposable test user in the target Cognito pool, set a permanent password through a secure prompt, and authenticate using the target app client. Keep passwords and tokens out of source control, shell history and screenshots. The lab used a Cognito ID token for the following authenticated requests.

| Method | Route | Expected behavior |
| --- | --- | --- |
| POST | `/payments` | `202` with payment ID and `PENDING` status |
| GET | `/payments/{paymentId}` | `200` for the owner; `404` for other users |

Example request body (synthetic only):

```json
{"orderId":"demo-001","amountMinor":1250,"currency":"USD"}
```

Send it over HTTPS with `Authorization: Bearer <JWT>`, `Content-Type: application/json` and a unique `Idempotency-Key` for a new payment. Reuse the key only to retry the same logical request.

## Limitations and future hardening

This is a validated lab, not a production-ready financial service. Important next steps for a real workload include:

- Separate AWS accounts and CloudFormation execution roles; manage all deployment policies as code and further restrict shared-role permissions.
- Pin artifact object versions or use immutable, integrity-verified artifacts. S3 versioning alone does not prevent replacement of the current object.
- Increase the regional Lambda concurrency quota (10 during the lab) before configuring reserved concurrency and performing load tests.
- Automate authenticated release gates; exercise retries, failure recovery, alarm delivery and backup restoration.
- Add deletion protection and deliberate retention policies. The lab table is disposable and deleted with its stack.
- Before integrating any real payment provider, implement provider-side idempotency, reconciliation, recoverable processing states, formal threat modelling and independent compliance review.

## Cost, cleanup and supporting documentation

The lab avoids EC2, RDS and NAT gateways, but KMS keys, CloudWatch, DynamoDB/PITR, S3 versions and service usage may incur charges. Do not assume that idle resources are free. Review actual AWS billing, retain sanitized evidence, and remove lab resources when no longer needed. Deleting the application stacks removes disposable data; versioned S3 artifacts require separate cleanup and KMS key deletion may be scheduled.

- [Cost control and cleanup](docs/COST-CONTROL-AND-CLEANUP.md)
- [Git and GitHub notes](docs/GIT-AND-GITHUB.md)
- [Interview notes](docs/interview-notes.md)
- [Evidence checklist](docs/SCREENSHOT-CHECKLIST.md)

Only sanitized evidence belongs in the repository. Never publish credentials, JWTs, account identifiers or unnecessary customer identifiers.
