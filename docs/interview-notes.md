# Interview talking points

## Why this architecture?

- **HTTP API + Cognito JWT:** authenticate callers before invoking business logic; avoid treating an API key as user authentication.
- **Lambda + SQS:** acknowledge the API request quickly and isolate asynchronous work from request latency and downstream availability.
- **DynamoDB:** store a small payment state record with on-demand capacity and point-in-time recovery; no relational joins are required for this prototype.
- **SQS DLQ:** retain poison messages after repeated failures for investigation and controlled redrive.
- **KMS:** encrypt SQS and DynamoDB data with a customer-managed key and automatic key rotation.
- **CloudFormation:** make infrastructure reviewable, repeatable, parameterized, and version-controlled.

## Reliability and idempotency

SQS standard queues provide at-least-once delivery, so consumers must tolerate duplicates. The API scopes an idempotency key to the authenticated Cognito subject and hashes the request body. A conditional DynamoDB write prevents two initial records for the same key. The worker conditionally transitions `PENDING` to `SUCCEEDED`, and partial batch responses allow only failed SQS records to be retried.

This sample has no external side effect. In a real payment integration, the worker must pass the stable `paymentId` as the payment provider's idempotency key, persist provider references, handle ambiguous timeouts, and reconcile uncertain outcomes. A conditional DynamoDB update alone cannot guarantee exactly-once charging.

## Security controls demonstrated

- Cognito JWT authorizer on both API routes.
- Payment status lookup scoped to the authenticated subject.
- Request allow-list; cardholder fields are rejected rather than silently accepted.
- No card number, CVV, or payment credentials in SQS, DynamoDB, or logs.
- Separate Lambda execution roles with resource-scoped DynamoDB, SQS, KMS, and CloudWatch permissions.
- KMS encryption, key rotation, S3 artifact bucket encryption, public-access blocking, and TLS-only bucket policy.
- CloudWatch log retention, worker error alarm, API 5xx alarm, and DLQ depth alarm.
- GitHub OIDC trust restricted to named GitHub Environments rather than long-lived AWS access keys.

## Deployment and rollback

The workflow packages Lambda code once and stores immutable, commit-keyed ZIP objects. It promotes the same object keys through development, staging, and production. Each environment assumes a distinct AWS deployment role and uses a distinct CloudFormation execution role. Production is protected by GitHub Environment reviewer approval.

CloudFormation deployment rolls back failed updates where supported. To reverse a successful application-code release, redeploy the previous artifact revision with `scripts/rollback.sh`. DynamoDB point-in-time recovery is disabled for dev/staging and enabled only in the optional production demonstration. The table is deleted with the stack because this prototype stores only disposable synthetic data; a real payment system needs explicit retention, backup, and recovery policies.

## Known limitations and next improvements

This is an interview prototype, not a production payment platform or PCI DSS certification package. Before production use:

1. Integrate a PCI-appropriate payment service provider using hosted fields/tokenization; never handle PAN/CVV directly.
2. Add a payment processing lease/recovery model, PSP idempotency, reconciliation, and a manual redrive runbook.
3. Add alert notification delivery (for example SNS to an on-call channel) and dashboards/SLOs.
4. Add API abuse controls such as WAF, per-customer quotas, and stronger request schema validation.
5. Use separate AWS accounts for development, staging, and production; add SCPs, CloudTrail, Config, GuardDuty, and centralized security logging.
6. Add integration tests against ephemeral AWS resources and deployment canaries before production promotion.
7. Review Checkov findings and the generated CloudFormation change set before production.
