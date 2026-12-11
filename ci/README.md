# GitHub Actions OIDC roles

Create three GitHub Environments named `development`, `staging`, and `production`.
Set `AWS_ROLE_ARN` and `CLOUDFORMATION_EXECUTION_ROLE_ARN` as environment secrets, and
`AWS_REGION` plus `ARTIFACT_BUCKET` as environment variables in each environment. The production environment should
require reviewer approval in GitHub settings.

Each role must trust GitHub's OIDC provider (`token.actions.githubusercontent.com`)
and restrict the `sub` claim to exactly one environment:

- `repo:OWNER/REPOSITORY:environment:development`
- `repo:OWNER/REPOSITORY:environment:staging`
- `repo:OWNER/REPOSITORY:environment:production`

Also require `token.actions.githubusercontent.com:aud` to equal `sts.amazonaws.com`.
Do not trust `repo:OWNER/REPOSITORY:*` for production.

Use separate CloudFormation execution roles for the three stacks and pass the
appropriate role to `aws cloudformation deploy --role-arn ...`. The GitHub role
should be limited to the environment's stack ARN, `s3:PutObject` on that
environment's artifact prefix, and `iam:PassRole` for that one CloudFormation
execution role. The workflow downloads the one GitHub Actions artifact created by
the validation job and uploads those exact ZIP bytes into each environment's own
artifact bucket; the environments do not need to share an S3 bucket. The CloudFormation
execution role should contain only the service permissions needed by
`infra/payment-service.yaml` and `iam:PassRole` restricted to the Lambda roles
created by that stack. The exact policy should be reviewed against the AWS
service authorization reference and your account's existing controls.

The workflow assumes the roles and artifact bucket already exist. Bootstrap the
artifact bucket once with `infra/bootstrap.yaml`; create the OIDC provider once
per AWS account if it does not already exist.
