"""Backend settings shared by all lambdas: environment, secrets and constants.

Environment values are read when used, not at import: each lambda only gets the env vars
it needs (terraform/main.tf), and a missing one should fail where it's used, naming it.

Secrets live in SSM Parameter Store as SecureString parameters, created by hand (see README).
Terraform passes only their names (PANPAN_*_PARAM) so the values never reach Terraform state
or the Lambda configuration.

Store settings that change without a deploy (fee, campaigns, schedule) are not here: they're
in store_config.json in the content bucket (shared/store_config.py).
"""
import json
import os
from functools import lru_cache

import boto3


class SettingsError(RuntimeError):
    pass


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SettingsError(f"{name} is not set for this lambda")
    return value


# ─── Environment ──────────────────────────────────────────────────────────────

def env() -> str:
    return os.environ.get("PANPAN_ENV", "dev")


def bucket_name() -> str:
    return _required("PANPAN_BUCKET_NAME")


def table_name() -> str:
    return _required("PANPAN_TABLE_NAME")


def queue_url() -> str:
    return _required("PANPAN_QUEUE_URL")


def from_email() -> str:
    """Store mailbox: sender of confirmation emails and contact address shown to customers."""
    return _required("PANPAN_FROM_EMAIL")


def appscript_url() -> str:
    return _required("PANPAN_APPSCRIPT_URL")


def active_experiments() -> list:
    return json.loads(os.environ.get("PANPAN_ACTIVE_EXPERIMENTS", "[]"))


# ─── Secrets (SSM Parameter Store) ───────────────────────────────────────────

@lru_cache(maxsize=None)
def _ssm_secret(parameter_name: str) -> str:
    # Cached per Lambda container: one SSM call per cold start
    resp = boto3.client("ssm").get_parameter(Name=parameter_name, WithDecryption=True)
    return resp["Parameter"]["Value"]


def _secret(param_env: str) -> str:
    return _ssm_secret(_required(param_env))


def gmail_password() -> str:
    return _secret("PANPAN_GMAIL_PASSWORD_PARAM")


def appscript_token() -> str:
    return _secret("PANPAN_APPSCRIPT_TOKEN_PARAM")


def clear_secret_cache() -> None:
    _ssm_secret.cache_clear()


# ─── Constants ───────────────────────────────────────────────────────────────

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
EMAIL_SENDER_NAME = "Pandemic Pantry"

APPSCRIPT_TIMEOUT_SECONDS = 20  # API Gateway and the Lambda both cap at 30s

MAX_NAME_LENGTH = 100

# Only for orders queued before checkout started stamping service_fee on them.
# Safe to delete once the queue has drained after that deploy.
LEGACY_SERVICE_FEE = 4.0

# ─── S3 keys (content bucket) ────────────────────────────────────────────────

PRODUCTS_KEY = "products_list.json"
NEWSLETTER_KEY = "newsletter.json"
STORE_CONFIG_KEY = "store_config.json"


def experiment_products_key(experiment_id: str, variant: str) -> str:
    return f"experiments/products_list_{experiment_id}_{variant}.json"
