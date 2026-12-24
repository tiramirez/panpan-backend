"""Store configuration shared by the api (GET /config, checkout) and send-email lambdas.

Source of truth: `store_config.json` in the content bucket (see config/store_config.example.json).
It's uploaded manually for now; an admin endpoint will write the same key later.
"""
from datetime import datetime, timedelta, timezone

from shared.s3 import read_json_optional
from shared.logger import get_logger
from shared import settings

logger = get_logger(__name__)

UTC = timezone.utc

# camelCase: served as-is to the frontend (panpan-frontend/src/types/catalog.ts StoreConfig)
REQUIRED_KEYS = ("serviceFee", "storeOpenDays", "schedule", "pickup", "contactEmail", "email", "campaigns")


class StoreConfigError(RuntimeError):
    pass


def load_store_config(s3_client, bucket: str) -> dict:
    """store_config.json from the bucket. Raises StoreConfigError if it's missing or incomplete."""
    config = read_json_optional(s3_client, bucket, settings.STORE_CONFIG_KEY)
    if config is None:
        raise StoreConfigError(f"s3://{bucket}/{settings.STORE_CONFIG_KEY} does not exist")
    if not isinstance(config, dict):
        raise StoreConfigError(f"{settings.STORE_CONFIG_KEY} must be a JSON object")
    missing = [k for k in REQUIRED_KEYS if k not in config]
    if missing:
        raise StoreConfigError(f"{settings.STORE_CONFIG_KEY} is missing keys: {', '.join(missing)}")
    return config


def campaign(config: dict, campaign_id: str):
    return next((c for c in config.get("campaigns", []) if c.get("id") == campaign_id), None)


def store_status(newsletter_updated_at, open_days: int, now=None) -> dict:
    """Open while the newsletter is at most `open_days` whole days old.

    `newsletter_updated_at` is the naive UTC timestamp written by the admin newsletter route;
    it doubles as the menu version stored on each order.
    """
    if not newsletter_updated_at:
        return {"isOpen": False, "menuVersion": None, "closesAt": None, "daysSinceUpdate": None}

    now = now or datetime.now(tz=UTC)
    updated_at = datetime.fromisoformat(newsletter_updated_at + "+00:00")
    days_since_update = (now - updated_at).days
    is_open = days_since_update <= open_days or settings.env() == "dev"
    return {
        "isOpen": is_open,
        "menuVersion": newsletter_updated_at,
        # First instant at which (now - updated_at).days > open_days
        "closesAt": (updated_at + timedelta(days=open_days + 1)).isoformat(),
        "daysSinceUpdate": days_since_update,
    }


def load_store_state(s3_client, bucket: str):
    """Returns (config, status) from store_config.json and newsletter.json."""
    config = load_store_config(s3_client, bucket)
    newsletter = read_json_optional(s3_client, bucket, settings.NEWSLETTER_KEY) or {}
    return config, store_status(newsletter.get("updated_at"), config["storeOpenDays"])


def service_fee_of(order: dict, config: dict) -> float:
    """Fee stamped on the order by checkout; the current config fee for orders queued before that."""
    fee = order.get("service_fee")
    if fee is None:
        logger.warning("Order has no service_fee; using store_config.json serviceFee")
        return float(config["serviceFee"])
    return float(fee)
