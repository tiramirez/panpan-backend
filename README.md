# panpan-backend

Lambda functions and Terraform infrastructure for the Panpan buying club.

## Structure

```
lambdas/
  api/          # FastAPI app (Mangum adapter) — handles all API Gateway routes
  send-email/   # SQS consumer — saves order to DynamoDB, sends Gmail confirmation
  shared/       # Lambda Layer — shared logger, S3, and DynamoDB utilities
terraform/
  main.tf       # DynamoDB, SQS, S3, IAM, Lambda, API Gateway resources
  variables.tf
  environments/
    dev.tfvars
    prod.tfvars
scripts/
  build.sh      # Builds a lambda zip into dist/
.github/workflows/
  deploy-infra.yml   # Terraform plan + apply on push to develop/prod
  deploy-lambdas.yml # Selective lambda deploy (only changed lambdas)
```

## Local development

```bash
make venv && make install
source .venv/bin/activate
pytest lambdas/lambda_test/test.py
```

## Deployment

Triggered automatically by GitHub Actions on push to `develop` (→ dev) or `prod` (→ prod).

- `deploy-infra.yml` — runs Terraform. Only changed lambdas are built/deployed.
- `deploy-lambdas.yml` — builds and deploys only the lambdas whose source paths changed.

## Configuration and secrets

All lambda settings are read through `lambdas/shared/settings.py`: env vars, secrets, constants and S3 keys. Nothing else reads `os.environ`.

**Env vars** are set per lambda in `terraform/main.tf`. Non-secret values per environment live in the committed `terraform/environments/<env>.tfvars`:

| tfvar | Env var | Used by |
|-------|---------|---------|
| `panpan_from_email` | `PANPAN_FROM_EMAIL` | api (contact address in errors), send-email (sender + contact) |
| `panpan_appscript_url` | `PANPAN_APPSCRIPT_URL` | admin (catalog sync; useless without the token) |

**Secrets** are SSM Parameter Store `SecureString` parameters (standard tier: no cost), encrypted with the default `aws/ssm` KMS key. They're created by hand and never pass through Terraform or CI. Terraform only passes their names (`PANPAN_*_PARAM`) and grants `ssm:GetParameter` on each one. The lambdas read them at runtime, cached per container.

| Parameter | Used by |
|-----------|---------|
| `/panpan/<env>/gmail-password` | send-email (Gmail app password for SMTP) |
| `/panpan/<env>/appscript-token` | admin (`?token=` for the Apps Script web app) |

Create or rotate them (repeat for `prod`):

```bash
aws ssm put-parameter --name /panpan/dev/gmail-password  --type SecureString --overwrite --value '<app password>'
aws ssm put-parameter --name /panpan/dev/appscript-token --type SecureString --overwrite --value '<token>'
```

Lambdas pick up a rotated value on their next cold start. To force it, redeploy or update the function configuration.

The Apps Script token must never be shipped to the frontend.

## Store config

Service fee, checkout donation/tip campaigns, schedule text and store-open days are not in code. The api lambda reads them from `store_config.json` in the content bucket (`panpan-<env>-content`) and serves them to the frontend via `GET /config`. Checkout uses the same file for the fee and tip/donation limits.

- `config/store_config.example.json` — committed example with placeholder values; tests run against it.
- `config/store_config.json` — gitignored, real values.
- Upload it manually (an admin endpoint will manage it later):
  ```bash
  aws s3 cp config/store_config.json s3://panpan-dev-content/store_config.json
  ```
- If the file is missing or lacks a required key, `GET /config` returns 500 and checkout rejects orders (`code: error`), so upload it before deploying.

| Key | Meaning |
|-----|---------|
| `serviceFee` | Fee added to every order; checkout stamps it on the queued order and the email/DB use that value |
| `storeOpenDays` | Store stays open this many whole days after the newsletter is published |
| `schedule` | `tagline`, `orderDeadline`, `pickup` (header text) and `closedMessage` (checkout rejection text) |
| `campaigns` | Checkout donation boxes, `id` `tip` or `donation`: `enabled`, `title`, `description`, `options` (`label`/`value`), `max` (enforced by checkout) |

Keys are camelCase because they're served as-is to the frontend (`panpan-frontend/src/types/catalog.ts`).

## Terraform

### Bootstrap (first time only)

The Terraform state bucket must be created manually before `terraform init` can run — this is a one-time step per AWS account:

```bash
aws s3api create-bucket \
  --bucket panpan-terraform-state \
  --region us-east-1

aws s3api put-bucket-versioning \
  --bucket panpan-terraform-state \
  --versioning-configuration Status=Enabled
```

### Usage

```bash
cd terraform
terraform init -backend-config="key=terraform/<workspace>/terraform.tfstate"
terraform workspace select dev   # or prod
terraform plan -var-file=environments/dev.tfvars
terraform apply
```

Non-sensitive variables live in `terraform/environments/{env}.tfvars` (committed). Secrets are SSM parameters read by the lambdas at runtime (see "Configuration and secrets"); Terraform never sees their values.
