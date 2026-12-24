import re
import smtplib
from email.message import EmailMessage

from shared.logger import get_logger, log_event
from shared import settings

logger = get_logger()


_WEIRD_WHITESPACE_RE = re.compile(
    "["
    "\u00a0"  # no-break space
    "\u1680"  # ogham space mark
    "\u2000-\u200b"  # en quad .. zero-width space
    "\u202f"  # narrow no-break space
    "\u205f"  # medium mathematical space
    "\u3000"  # ideographic space
    "\ufeff"  # zero-width no-break space (BOM)
    "]"
)


def clean_text(text: str) -> str:
    if not isinstance(text, str):
        return text
    return _WEIRD_WHITESPACE_RE.sub(" ", text)


def email_body_template(order_id, order_subtotal, donation, service_fee, str_products, config, tip=None):
    tip_line = f"TIP: ${float(tip):.2f}\n" if tip is not None else ""
    pickup = config["pickup"]
    windows = "\n".join(f"    * {window}" for window in pickup["windows"])
    return f"""
Hi there,
Thank you for placing an order with Pan Pan.
Your order ID is #{order_id.upper()}. Below is a copy of the order we received.

For support with your order or for any questions, email us at {config["contactEmail"]}.
You can pick up your share at {pickup["location"]}, {pickup["address"]} during our weekly pick up windows:
{windows}

See you later this week!

- The Pan Pan Team
-------------------------
Order details:
{str_products}
-------------------------
SUBTOTAL: ${float(order_subtotal):.2f}
DONATION: ${float(donation):.2f}
{tip_line}SERVICE FEE: ${float(service_fee):.2f}
-------------------------
TOTAL: ${float(order_subtotal) + float(donation) + float(tip or 0) + float(service_fee):.2f}
""".strip()


def send_email(email, order_id, order_subtotal, donation, service_fee, str_products, config, cc=None, tip=None):
    cc = [a for a in (cc or []) if a]
    logger.info(f"Sending confirmation email to {email}, cc={cc}, order {order_id}")

    email = clean_text(email)
    order_id = clean_text(order_id)

    if not email or not email.strip() or "@" not in email:
        raise ValueError(f"Invalid recipient email: {email!r}")
    if not order_id or not order_id.strip():
        raise ValueError(f"Invalid order_id: {order_id!r}")
    str_products = clean_text(str_products)
    body = clean_text(email_body_template(order_id, order_subtotal, donation, service_fee, str_products, config, tip))

    msg = EmailMessage()
    sender = settings.gmail_username()
    msg["From"] = f"{config['email']['senderName']} <{sender}>"
    msg["To"] = email
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = f"Your order was received: {order_id.upper()}"
    msg.set_payload(body, charset="utf-8")

    smtp = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT)
    smtp.ehlo()
    smtp.starttls()
    smtp.login(sender, settings.gmail_password())
    try:
        status = smtp.sendmail(msg["From"], [email] + cc, msg.as_string())
        log_event(logger, "email_sent", order_id=order_id, email_domain=email.split("@")[-1])
    except Exception as e:
        logger.error(f"Error sending email: {e}")
        log_event(logger, "email_failed", order_id=order_id, error_type=type(e).__name__)
        status = None
    logger.info(f"sendmail_status: {status}")
    smtp.quit()
