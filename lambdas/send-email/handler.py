import json

from boto3 import client

import confirmation_email
import process_order
from shared import settings
from shared.logger import get_logger
from shared.store_config import load_store_config, service_fee_of

logger = get_logger(__name__)


def lambda_handler(event, _context):
    try:
        body = event["Records"][0]["body"]
        if isinstance(body, str):
            request = json.loads(body)
        else:
            request = body

        order_id = request.get("order_id")
        order = request.get("order")
        short_id = str(order_id)[:6]
        email = order.get("email")
        products = order.get("products")

        logger.info(f"Processing order #{short_id}")
        # Loaded before saving: the email needs it, and older orders take their fee from it
        config = load_store_config(client("s3"), settings.bucket_name())
        service_fee = service_fee_of(order, config)
        order["service_fee"] = service_fee

        if not process_order.save_order(**request):
            return {"statusCode": 200, "body": json.dumps(f"Duplicate order ignored. Order ID {short_id}")}

        subtotal = 0.0
        str_products = ""
        for product in products:
            str_products += f"* ({product.get('product_quantity')} x ${float(product.get('unit_price')):5.2f}) - {product.get('product_name')}\n"
            subtotal += float(product.get("unit_price")) * float(product.get("product_quantity"))

        additional_emails = order.get("additionalEmails", [])
        confirmation_email.send_email(
            email=email,
            order_id=short_id,
            order_subtotal=str(subtotal),
            donation=order.get("donation"),
            service_fee=service_fee,
            str_products=str_products,
            cc=additional_emails,
            tip=order.get("tip"),
            config=config,
        )
        logger.info(f"Confirmation email sent to: {email}, cc={additional_emails}")

        return {"statusCode": 200, "body": json.dumps(f"Confirmation email sent. Order ID {short_id}")}

    except Exception as e:
        logger.error(f"Error: {e}")
        return {"statusCode": 500, "body": json.dumps("ERROR POST Execution")}
