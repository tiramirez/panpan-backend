import json
import uuid

from boto3 import client
from fastapi import APIRouter
from pydantic import BaseModel

from shared.s3 import read_json
from shared.store_config import campaign, load_store_state
from shared.logger import get_logger, log_event
from shared import settings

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
    if len(first) > settings.MAX_NAME_LENGTH or len(last) > settings.MAX_NAME_LENGTH:
        return "too_long"
    if not any(c.isalpha() for c in first) or not any(c.isalpha() for c in last):
        return "no_letters"
    return None


def _amount_problem(body: dict, field: str, max_amount: float, allow_strings: bool):
    """Returns a rejection reason for an optional money field, or None if absent/valid."""
    if field not in body:
        return None
    value = body[field]
    if isinstance(value, bool):
        return "not_a_number"
    if allow_strings and isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return "not_a_number"
    if not isinstance(value, (int, float)) or value != value:  # NaN
        return "not_a_number"
    if not 0 <= value <= max_amount:
        return "out_of_range"
    return None


def _reprice_products(body: dict, catalog: dict):
    """Replace client prices with catalog prices in place. Returns a rejection reason, or None."""
    products = body.get("products")
    if not isinstance(products, list) or not products:
        return "empty"
    for product in products:
        if not isinstance(product, dict):
            return "malformed"
        quantity = product.get("product_quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return "bad_quantity"
        price = catalog.get(str(product.get("product_name") or "").strip())
        if price is None:
            return "unavailable"
        product["unit_price"] = price
    return None


def _reject(code: str, title: str, body: str, **extra):
    return {"ok": False, "code": code, "message": "ERROR POST Execution", "title": title, "body": body, **extra}


@router.post("/checkout")
def checkout(body: dict):
    name_problem = _validate_names(body)
    if name_problem:
        log_event(logger, "checkout_invalid_name", reason=name_problem)
        return _reject(
            "invalid_name",
            "Please check your name",
            "First and last name are required and must be different. If you saved your info, re-enter it before placing the order.",
        )

    contact_email = None
    try:
        bucket = settings.bucket_name()
        queue_url = settings.queue_url()
        s3 = client("s3")
        config, status = load_store_state(s3, bucket)
        contact_email = config["contactEmail"]

        tip_max = (campaign(config, "tip") or {}).get("max", 0)
        tip_problem = _amount_problem(body, "tip", tip_max, allow_strings=False)
        if tip_problem:
            log_event(logger, "checkout_invalid_tip", reason=tip_problem)
            return _reject("invalid_tip", "Please check your tip", f"Tips must be an amount between $0 and ${tip_max}.")

        donation_max = (campaign(config, "donation") or {}).get("max", 0)
        donation_problem = _amount_problem(body, "donation", donation_max, allow_strings=True)
        if donation_problem:
            log_event(logger, "checkout_invalid_donation", reason=donation_problem)
            return _reject(
                "invalid_donation",
                "Please check your donation",
                f"Donations must be an amount between $0 and ${donation_max}.",
            )

        if not status["isOpen"]:
            logger.info("Store is closed (newsletter last updated %s days ago)", status["daysSinceUpdate"])
            log_event(logger, "checkout_rejected", days_since_update=status["daysSinceUpdate"])
            return _reject("closed", "We are closed", config["schedule"]["closedMessage"])

        catalog = {
            str(item.get("name") or "").strip(): item["price"]
            for item in read_json(s3, bucket, settings.PRODUCTS_KEY).get("Items", [])
            if item.get("price") is not None
        }
        products_problem = _reprice_products(body, catalog)
        if products_problem:
            log_event(logger, "checkout_invalid_products", reason=products_problem)
            return _reject(
                "invalid_products",
                "Please check your cart",
                "Some products in your cart are no longer available. Please reload the page and try again.",
            )

        # Server-side values: never trust what the client sent for these
        body["service_fee"] = config["serviceFee"]
        menu_version = status["menuVersion"]

        order_id = _order_id_from(body)
        sqs = client("sqs")
        sqs.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps({
                "order_id": order_id,
                "order": body,
                "menu_version": menu_version,
            }),
        )

        logger.info("Order %s queued successfully", order_id)
        log_event(logger, "checkout_completed", order_id=order_id, product_count=len(body["products"]), menu_version=menu_version)
        return {
            "ok": True,
            "code": "ok",
            "message": "Successful POST Execution",
            "title": "Congratulations!",
            "body": f"We received your order #{str(order_id)[:6].upper()}. Thank you for placing an order with Pan Pan. A confirmation email will be sent to the email address you provided.",
        }
    except Exception as e:
        logger.exception("Checkout error: %s", e)
        log_event(logger, "checkout_error", error_type=type(e).__name__)
        # The config itself may be what failed to load, so the contact address is optional
        contact = f" If the error persists email us at {contact_email}." if contact_email else ""
        return _reject("error", "We are sorry! :(", f"Please, try again later.{contact}", details=str(e))
