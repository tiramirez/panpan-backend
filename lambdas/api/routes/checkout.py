import json
import os
import uuid
from datetime import datetime, timezone

from boto3 import client
from fastapi import APIRouter
from pydantic import BaseModel

from shared.s3 import read_json
from shared.logger import get_logger, log_event

UTC = timezone.utc

router = APIRouter()
logger = get_logger(__name__)


class CheckoutRequest(BaseModel):
    class Config:
        extra = "allow"


def _order_id_from(body: dict) -> str:
    """Use the client's checkout_id as order_id so retried/double submits dedupe downstream."""
    try:
        return str(uuid.UUID(str(body.get("checkout_id"))))
    except (ValueError, TypeError):
        return str(uuid.uuid4())


MAX_NAME_LENGTH = 100


def _normalize_name(value) -> str:
    return " ".join(str(value or "").split())


def _validate_names(body: dict):
    """Normalize firstName/lastName in place. Returns a rejection reason, or None if valid."""
    first = _normalize_name(body.get("firstName"))
    last = _normalize_name(body.get("lastName"))
    body["firstName"], body["lastName"] = first, last

    if not first:
        return "missing_first"
    if not last:
        return "missing_last"
    if first.casefold() == last.casefold():
        return "same"
    if len(first) > MAX_NAME_LENGTH or len(last) > MAX_NAME_LENGTH:
        return "too_long"
    if not any(c.isalpha() for c in first) or not any(c.isalpha() for c in last):
        return "no_letters"
    return None


MAX_TIP = 1000


def _tip_problem(body: dict):
    """Returns a rejection reason for the optional tip, or None if absent/valid."""
    if "tip" not in body:
        return None
    tip = body["tip"]
    if isinstance(tip, bool) or not isinstance(tip, (int, float)):
        return "not_a_number"
    if not 0 <= tip <= MAX_TIP:
        return "out_of_range"
    return None


@router.post("/checkout")
def checkout(body: dict):
    name_problem = _validate_names(body)
    if name_problem:
        log_event(logger, "checkout_invalid_name", reason=name_problem)
        return {
            "message": "ERROR POST Execution",
            "title": "Please check your name",
            "body": "First and last name are required and must be different. If you saved your info, re-enter it before placing the order.",
        }

    tip_problem = _tip_problem(body)
    if tip_problem:
        log_event(logger, "checkout_invalid_tip", reason=tip_problem)
        return {
            "message": "ERROR POST Execution",
            "title": "Please check your tip",
            "body": f"Tips must be an amount between $0 and ${MAX_TIP}.",
        }

    try:
        bucket = os.environ["PANPAN_BUCKET_NAME"]
        queue_url = os.environ["PANPAN_QUEUE_URL"]

        s3 = client("s3")
        newsletter = read_json(s3, bucket, "newsletter.json")
        update_str = newsletter.get("updated_at")
        updated_at = datetime.fromisoformat(update_str + "+00:00")
        now = datetime.now(tz=UTC)
        days_since_update = (now - updated_at).days

        if days_since_update > 3 and os.environ["PANPAN_ENV"] != "dev":
            logger.info("Store is closed (newsletter last updated %d days ago)", days_since_update)
            log_event(logger, "checkout_rejected", days_since_update=days_since_update)
            return {
                "message": "Successful POST Execution",
                "title": "We are closed",
                "body": "We open on Monday at 17:00 and close on Thursdays at 18:00",
            }

        order_id = _order_id_from(body)
        sqs = client("sqs")
        sqs.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps({
                "order_id": order_id,
                "order": body,
                "menu_version": update_str,
            }),
        )

        logger.info("Order %s queued successfully", order_id)
        log_event(logger, "checkout_completed", order_id=order_id, product_count=len(body.get("products", [])), menu_version=update_str)
        return {
            "message": "Successful POST Execution",
            "title": "Congratulations!",
            "body": f"We received your order #{str(order_id)[:6].upper()}. Thank you for placing an order with Pan Pan. A confirmation email will be sent to the email address you provided.",
        }
    except Exception as e:
        logger.exception("Checkout error: %s", e)
        log_event(logger, "checkout_error", error_type=type(e).__name__)
        return {
            "message": "ERROR POST Execution",
            "title": "We are sorry! :(",
            "body": "Please, try again later. If the error persists email us at pandemicpantrywest@gmail.com.",
            "details": str(e),
        }
