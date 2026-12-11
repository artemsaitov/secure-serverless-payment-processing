# Cost control and complete cleanup

This is a disposable, synthetic payment-processing portfolio project. It must not process real cardholder data or real payments.

## Before deployment

1. Choose one AWS Region and use it consistently for every stack and CLI command.
2. Create an AWS Budget (suggested alert thresholds: 50%, 80%, and 100% of a small monthly target such as USD 5). A budget is an alert, not a hard spending cap, and notifications can lag actual usage.
3. Check Cost Explorer before deployment so existing account spend is distinguishable from this project.
4. Deploy `dev` only first. The GitHub Actions workflow runs validation on pushes; deployments are started manually and default to `dev`.
5. Do not deploy `staging` or `prod` unless you specifically need to demonstrate promotion. The workflow promotes one packaged artifact through the selected stages in the same run.

## Resources that can incur charges

| Resource | Billing dimension / risk | Project control |
|---|---|---|
| AWS KMS customer-managed key | Key storage is currently USD 1 per key-month, prorated hourly, plus billable API requests | One key per deployed environment; stack deletion schedules key deletion |
| DynamoDB | On-demand reads/writes, storage, and optional point-in-time recovery | PAY_PER_REQUEST; PITR off in dev/staging and on only in the optional prod demonstration |
| CloudWatch | Log ingestion/storage and metric alarms | Explicit log groups with 14/30/90-day retention |
| API Gateway HTTP API | Requests and data transfer | Low-volume manual tests |
| Lambda | Requests and execution duration | 128 MB functions and reserved concurrency limits |
| SQS | Requests and message storage | Short test cycles and bounded message retention |
| Cognito | Monthly active users; SMS/email delivery can have separate charges | One disposable test user; avoid SMS MFA for this exercise |
| S3 artifact bucket | Object storage, requests, and retained object versions | Versioned bucket; empty all versions before deleting the bucket |

AWS CloudFormation itself has no additional charge for standard AWS resource types; the resources it creates are billed normally. Pricing varies by Region and usage. Check the official pricing pages before deployment: [KMS](https://aws.amazon.com/kms/pricing/), [DynamoDB](https://aws.amazon.com/dynamodb/pricing/), [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/), [Lambda](https://aws.amazon.com/lambda/pricing/), [API Gateway](https://aws.amazon.com/api-gateway/pricing/), [SQS](https://aws.amazon.com/sqs/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/), and [S3](https://aws.amazon.com/s3/pricing/).

## Teardown order

Do not assume that deleting a CloudFormation stack removes every related item. Follow this order for each environment:

1. Record any screenshots and outputs you want to keep. Never save access tokens, passwords, or secret values in screenshots.
2. Delete the application stack: `aws cloudformation delete-stack --stack-name payment-dev --region YOUR_REGION` (replace the stack name for staging/prod).
3. Wait for completion: `aws cloudformation wait stack-delete-complete --stack-name payment-dev --region YOUR_REGION`.
4. Confirm the stack is gone and inspect CloudFormation events for `DELETE_FAILED` or retained resources.
5. The DynamoDB table is explicitly configured with `DeletionPolicy: Delete` because this project uses disposable synthetic data. Confirm it is gone: `aws dynamodb list-tables --region YOUR_REGION`.
6. The customer-managed KMS key enters its configured 7-day pending-deletion window when CloudFormation deletes it. AWS KMS does not charge the monthly key-storage fee while a key is scheduled for deletion, but do not cancel deletion unless you intentionally want to keep the key.
7. When no environments use the artifact bucket, delete all current objects, noncurrent versions, and delete markers from the versioned S3 bucket. `aws s3 rm s3://YOUR_BUCKET --recursive` alone does not remove all historical versions. Use the S3 console's empty-bucket action or a version-aware deletion procedure.
8. Delete the bootstrap stack: `aws cloudformation delete-stack --stack-name payment-artifacts-bootstrap --region YOUR_REGION`, then wait for `stack-delete-complete`. The bucket must be empty first.
9. Check CloudWatch Log Groups, KMS keys, DynamoDB tables, S3 buckets, Cognito user pools, and CloudFormation stacks in the deployed Region. Also check other Regions if you experimented outside the chosen Region.
10. Revisit Cost Explorer and the Bills page after usage data has had time to appear.

The application table is set to delete with its stack only because all records are synthetic and disposable. For a real payment system, data retention, backups, legal obligations, and key lifecycle policies must be designed differently.

## Quick pre-deployment checklist

- [ ] Correct AWS account confirmed with `aws sts get-caller-identity`
- [ ] Correct Region confirmed
- [ ] Budget alerts configured
- [ ] `dev` selected; staging/prod intentionally deferred
- [ ] No PAN, CVV, credentials, or real customer data used
- [ ] CloudFormation change set reviewed before execution

## Quick post-deployment checklist

- [ ] Capture required screenshots
- [ ] Test one successful synthetic payment and one idempotent retry
- [ ] Check CloudWatch logs and alarms
- [ ] Delete the stack when finished
- [ ] Empty versioned S3 artifact bucket and delete bootstrap stack
- [ ] Verify no project resources remain
