import sys
import os
import importlib.util
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/shared"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/send-email"))

from unittest.mock import patch, MagicMock


@pytest.fixture(autouse=True)
def uploaded_store_config(store_config):
    """The handler reads store_config.json for the email text and older orders' fee."""


def _import_send_email_handler():
    handler_path = os.path.join(os.path.dirname(__file__), "../../lambdas/send-email/handler.py")
    spec = importlib.util.spec_from_file_location("send_email_handler", handler_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_sqs_event(order_id="abc123", email="test@example.com"):
    import json
    return {
        "Records": [{
            "body": json.dumps({
                "order_id": order_id,
                "menu_version": "2026-06-12",
                "order": {
                    "email": email,
                    "phone": "555-0000",
                    "firstName": "Jane",
                    "lastName": "Doe",
                    "comments": "",
                    "donation": "2.00",
                    "products": [
                        {"product_name": "Apples", "product_quantity": 2, "unit_price": 3.0}
                    ],
                },
            })
        }]
    }


def test_handler_success(dynamodb_table):
    with patch("smtplib.SMTP") as mock_smtp:
        mock_smtp.return_value.__enter__ = MagicMock()
        mock_smtp.return_value.sendmail = MagicMock(return_value={})
        mock_smtp.return_value.quit = MagicMock()
        mock_smtp.return_value.ehlo = MagicMock()
        mock_smtp.return_value.starttls = MagicMock()
        mock_smtp.return_value.login = MagicMock()

        handler = _import_send_email_handler()
        result = handler.lambda_handler(make_sqs_event(), {})
        assert result["statusCode"] == 200


def test_handler_duplicate_order_skips_email(dynamodb_table):
    with patch("confirmation_email.send_email") as mock_send:
        handler = _import_send_email_handler()
        handler.lambda_handler(make_sqs_event(order_id="dup123"), {})
        mock_send.reset_mock()

        result = handler.lambda_handler(make_sqs_event(order_id="dup123"), {})
        assert result["statusCode"] == 200
        assert "Duplicate" in result["body"]
        mock_send.assert_not_called()
        assert len(dynamodb_table.scan()["Items"]) == 1


def _sent_body(mock_smtp):
    from email import message_from_string
    raw = mock_smtp.return_value.sendmail.call_args[0][2]
    return message_from_string(raw).get_payload(decode=True).decode("utf-8")


def _tip_event(tip):
    import json
    event = make_sqs_event(order_id=f"tip-{tip}")
    body = json.loads(event["Records"][0]["body"])
    body["order"]["tip"] = tip
    event["Records"][0]["body"] = json.dumps(body)
    return event


def test_handler_email_without_tip(dynamodb_table):
    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        result = handler.lambda_handler(make_sqs_event(order_id="no-tip"), {})

        assert result["statusCode"] == 200
        body = _sent_body(mock_smtp)
        assert "TIP:" not in body
        assert "TOTAL: $12.00" in body


def test_handler_email_with_tip(dynamodb_table):
    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        result = handler.lambda_handler(_tip_event(2.5), {})

        assert result["statusCode"] == 200
        body = _sent_body(mock_smtp)
        assert "TIP: $2.50" in body
        assert "TOTAL: $14.50" in body


def test_handler_email_uses_order_service_fee(dynamodb_table):
    import json
    event = make_sqs_event(order_id="fee-55")
    body = json.loads(event["Records"][0]["body"])
    body["order"]["service_fee"] = 5.5
    event["Records"][0]["body"] = json.dumps(body)

    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        assert handler.lambda_handler(event, {})["statusCode"] == 200
        sent = _sent_body(mock_smtp)
        assert "SERVICE FEE: $5.50" in sent
        assert "TOTAL: $13.50" in sent


def test_handler_email_uses_store_config_text(dynamodb_table):
    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        assert handler.lambda_handler(make_sqs_event(order_id="cfg-text"), {})["statusCode"] == 200

        sent = _sent_body(mock_smtp)
        assert "email us at store@example.com" in sent
        assert "<pickup location>, <street address, city, state>" in sent
        assert "    * <Day> <start>–<end>" in sent
        from_header = mock_smtp.return_value.sendmail.call_args[0][0]
        assert from_header == "Store Name <sender@example.com>"
        mock_smtp.return_value.login.assert_called_once_with("sender@example.com", "test-password")


def test_handler_fee_falls_back_to_store_config_for_older_orders(dynamodb_table):
    # make_sqs_event has no service_fee, like orders queued before checkout stamped it
    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        handler.lambda_handler(make_sqs_event(order_id="old-order"), {})
        assert "SERVICE FEE: $4.00" in _sent_body(mock_smtp)
    assert dynamodb_table.scan()["Items"][0]["service_fee"] == 4


def test_handler_fails_without_store_config(dynamodb_table, s3_bucket):
    s3_bucket.delete_object(Bucket="panpan-test-content", Key="store_config.json")
    with patch("smtplib.SMTP") as mock_smtp:
        handler = _import_send_email_handler()
        assert handler.lambda_handler(make_sqs_event(order_id="no-cfg"), {})["statusCode"] == 500
        mock_smtp.return_value.sendmail.assert_not_called()
    assert dynamodb_table.scan()["Items"] == []
