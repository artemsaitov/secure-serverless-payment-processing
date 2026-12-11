# Portfolio screenshot checklist

Capture screenshots as you complete each milestone. Save sanitized images in `docs/screenshots/` and use the filenames below so the README can reference them consistently. Screenshots are evidence for an interview, not a substitute for source code or test results.

## Before deployment

- `01-repository-structure.png` — GitHub repository root showing README, `infra/`, `src/`, `tests/`, `scripts/`, and `.github/workflows/`.
- `02-github-actions-validation.png` — successful CI run showing unit tests, cfn-lint, and Checkov.

## Development deployment

- `03-cloudformation-stack-complete.png` — CloudFormation stack in `CREATE_COMPLETE` or `UPDATE_COMPLETE`, with the stack name and Region visible.
- `04-cloudformation-resources.png` — CloudFormation Resources tab showing API Gateway, Lambda, SQS, DynamoDB, Cognito, KMS, IAM, and CloudWatch resources.
- `05-api-gateway-authorizer.png` — HTTP API routes and JWT authorizer configuration.
- `06-lambda-functions.png` — API and worker Lambda functions with runtime and memory/timeout settings visible.
- `07-sqs-dlq.png` — primary queue redrive policy and dead-letter queue configuration.
- `08-dynamodb-encryption.png` — table capacity mode and encryption settings; show PITR state accurately for the environment.
- `09-iam-least-privilege.png` — Lambda execution role policy showing resource-scoped permissions.
- `10-cloudwatch-monitoring.png` — alarms and log groups with retention settings.

## Functional test and CI/CD

- `11-api-success-response.png` — successful synthetic payment response with the token and any personal identifiers hidden.
- `12-dynamodb-payment-status.png` — synthetic record showing the payment state transition; hide any user identifiers.
- `13-idempotency-test.png` — repeated request with the same idempotency key returning the same payment identifier.
- `14-github-promotion.png` — GitHub Actions run showing the same artifact promoted through the selected environments and separate environment roles.
- `15-production-approval.png` — production environment approval gate, if you complete that stage.

## Teardown evidence

- `16-cloudformation-delete-complete.png` — application stack in `DELETE_COMPLETE`.
- `17-cleanup-verification.png` — sanitized CLI/console evidence that the DynamoDB table, S3 artifact bucket, and other project resources have been removed or are in the expected KMS pending-deletion state.

## Screenshot safety rules

Never capture or commit: AWS access keys, secret access keys, session tokens, passwords, Cognito JWTs, authorization headers, private keys, `.env` files, or real payment/customer data. Redact account IDs and email addresses in screenshots intended for a public repository. Do not claim PCI DSS compliance based on these screenshots.
