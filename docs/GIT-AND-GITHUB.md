# Git and GitHub setup

## Initialize the local repository

From the project root:

```bash
git init -b main
git status
git add .
git status  # inspect staged files before committing
```

Set your own commit identity if Git has not been configured on this computer:

```bash
git config user.name "Your Name"
git config user.email "YOUR_GITHUB_NOREPLY_EMAIL"
```

Create the initial commit:

```bash
git commit -m "chore: add secure serverless payment infrastructure scaffold"
```

## Create the GitHub repository

1. Create a new GitHub repository named `secure-serverless-payment-processing`.
2. Start with an empty repository (do not generate another README or license; this project already has a README).
3. For a portfolio project, keep it private while credentials, account identifiers, and screenshots are being reviewed. Make it public only after a security review.
4. Add the remote and push:

```bash
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/secure-serverless-payment-processing.git
git push -u origin main
```

SSH is also fine if your GitHub SSH key is already configured.

## Branch and pull-request workflow

- `main`: reviewed, deployable code.
- `feature/<short-description>`: isolated changes.
- Open a pull request into `main`; GitHub Actions validates code, tests, and CloudFormation templates.
- Merge only after required checks pass.
- Start deployment explicitly with Actions → `validate-and-promote` → Run workflow. Choose `dev` first. Choose `staging` or `prod` only when intentionally promoting.
- Configure GitHub Environments named `development`, `staging`, and `production`. Production should require reviewer approval. Each environment gets its own AWS role ARN and configuration variables.

## Secrets and repository hygiene

- Use GitHub OIDC and short-lived role sessions; do not store AWS access keys in GitHub secrets.
- Store only `AWS_ROLE_ARN` and the CloudFormation execution role ARN as environment secrets, plus non-secret Region and artifact bucket values as environment variables.
- Never commit `.env`, AWS credentials, Cognito tokens, private keys, Lambda ZIPs, or build outputs.
- Review `git status` and `git diff --cached` before every commit.
- If a secret is committed, deleting the file in a later commit is not enough: revoke/rotate the secret and clean the Git history.
