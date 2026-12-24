import json
import sys
import os
import pytest
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/shared"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/api"))

from unittest.mock import patch, MagicMock


@pytest.fixture(autouse=True)
def products_list(s3_bucket, store_config):
    """Checkout prices orders from the catalog and reads limits from store_config.json."""
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="products_list.json",
        Body=json.dumps({"Items": [
            {"name": "Apples", "price": 3.0, "unit": "each", "category": "Produce"},
            {"name": "Bread", "price": 6.5, "unit": "each", "category": "Bread"},
        ]}).encode(),
    )


def make_checkout_body():
    return {
        "email": "test@example.com",
        "firstName": "Jane",
        "lastName": "Doe",
        "phone": "555-1234",
        "comments": "",
        "donation": "2.00",
        "products": [
            {"product_name": "Apples", "product_quantity": 2, "unit_price": 3.0}
        ],
    }


def _updated_at(days_ago):
    return (datetime.now(tz=timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S")


def test_checkout_success(s3_bucket, sqs_queue):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(1)}).encode(),
    )

    from routes.checkout import checkout
    result = checkout(make_checkout_body())
    assert result["title"] == "Congratulations!"


def test_checkout_closed(s3_bucket, sqs_queue):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(5)}).encode(),
    )

    from routes.checkout import checkout
    result = checkout(make_checkout_body())
    assert result["title"] == "We are closed"


def _queued_order_id(sqs):
    queue_url = os.environ["PANPAN_QUEUE_URL"]
    msg = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1)["Messages"][0]
    sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=msg["ReceiptHandle"])
    return json.loads(msg["Body"])["order_id"]


def test_checkout_uses_checkout_id_as_order_id(s3_bucket, sqs_queue):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(1)}).encode(),
    )
    checkout_id = "3f2b8c1e-9d4a-4e6b-8f1a-2c3d4e5f6a7b"

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "checkout_id": checkout_id})
    assert result["title"] == "Congratulations!"
    assert _queued_order_id(sqs_queue) == checkout_id


@pytest.mark.parametrize("checkout_id", [None, "", "not-a-uuid", 123])
def test_checkout_invalid_checkout_id_gets_new_uuid(s3_bucket, sqs_queue, checkout_id):
    import uuid
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(1)}).encode(),
    )

    from routes.checkout import checkout
    checkout({**make_checkout_body(), "checkout_id": checkout_id})
    uuid.UUID(_queued_order_id(sqs_queue))


def _open_store(s3_bucket):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(1)}).encode(),
    )


def _queue_is_empty(sqs):
    resp = sqs.receive_message(QueueUrl=os.environ["PANPAN_QUEUE_URL"], MaxNumberOfMessages=1)
    return not resp.get("Messages")


@pytest.mark.parametrize("first,last", [
    ("", "Doe"),
    ("   ", "Doe"),
    (None, "Doe"),
    ("Jane", ""),
    ("Doe", "Doe"),
    ("doe", "DOE"),
    (" Jane  Doe", "jane doe "),
    ("J" * 101, "Doe"),
    ("123", "Doe"),
    ("Jane", "..."),
])
def test_checkout_rejects_invalid_names(s3_bucket, sqs_queue, first, last):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "firstName": first, "lastName": last})
    assert result["message"] == "ERROR POST Execution"
    assert result["title"] == "Please check your name"
    assert _queue_is_empty(sqs_queue)


@pytest.mark.parametrize("first,last", [
    ("José", "Núñez"),
    ("Mary Ann", "O'Brien-Smith"),
    ("李", "小龙"),
])
def test_checkout_accepts_valid_names(s3_bucket, sqs_queue, first, last):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "firstName": first, "lastName": last})
    assert result["title"] == "Congratulations!"


def test_checkout_normalizes_names_before_queueing(s3_bucket, sqs_queue):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    checkout({**make_checkout_body(), "firstName": "  Mary   Ann ", "lastName": " Doe "})
    msg = sqs_queue.receive_message(QueueUrl=os.environ["PANPAN_QUEUE_URL"], MaxNumberOfMessages=1)["Messages"][0]
    order = json.loads(msg["Body"])["order"]
    assert order["firstName"] == "Mary Ann"
    assert order["lastName"] == "Doe"


@pytest.mark.parametrize("tip", [1001, -1, "abc", None, True])
def test_checkout_rejects_invalid_tip(s3_bucket, sqs_queue, tip):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "tip": tip})
    assert result["title"] == "Please check your tip"
    assert _queue_is_empty(sqs_queue)


@pytest.mark.parametrize("extra", [{}, {"tip": 0}, {"tip": 2.5}, {"tip": 1000}])
def test_checkout_accepts_valid_or_missing_tip(s3_bucket, sqs_queue, extra):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), **extra})
    assert result["title"] == "Congratulations!"


def _queued_order(sqs):
    msg = sqs.receive_message(QueueUrl=os.environ["PANPAN_QUEUE_URL"], MaxNumberOfMessages=1)["Messages"][0]
    return json.loads(msg["Body"])["order"]


def test_checkout_success_has_ok_and_code(s3_bucket, sqs_queue):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout(make_checkout_body())
    assert result["ok"] is True
    assert result["code"] == "ok"
    assert result["message"] == "Successful POST Execution"


def test_checkout_closed_is_an_error(s3_bucket, sqs_queue):
    # Old clients clear the cart on 'Successful POST Execution'; closed must not look like success
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _updated_at(5)}).encode(),
    )

    from routes.checkout import checkout
    result = checkout(make_checkout_body())
    assert result["ok"] is False
    assert result["code"] == "closed"
    assert result["message"] == "ERROR POST Execution"
    assert _queue_is_empty(sqs_queue)


def test_checkout_closed_without_newsletter(s3_bucket, sqs_queue):
    from routes.checkout import checkout
    result = checkout(make_checkout_body())
    assert result["code"] == "closed"


def test_checkout_errors_without_store_config(s3_bucket, sqs_queue):
    _open_store(s3_bucket)
    s3_bucket.delete_object(Bucket="panpan-test-content", Key="store_config.json")

    from routes.checkout import checkout
    assert checkout(make_checkout_body())["code"] == "error"
    assert _queue_is_empty(sqs_queue)


def test_checkout_reprices_from_catalog(s3_bucket, sqs_queue):
    _open_store(s3_bucket)
    body = make_checkout_body()
    body["products"] = [
        {"product_name": "Apples", "product_quantity": 2, "unit_price": 0.01},
        {"product_name": "Bread", "product_quantity": 1, "unit_price": 0},
    ]

    from routes.checkout import checkout
    assert checkout(body)["ok"] is True
    products = _queued_order(sqs_queue)["products"]
    assert [p["unit_price"] for p in products] == [3.0, 6.5]


@pytest.mark.parametrize("products", [
    [],
    None,
    [{"product_name": "Caviar", "product_quantity": 1, "unit_price": 1.0}],
    [{"product_name": "Apples", "product_quantity": 0, "unit_price": 3.0}],
    [{"product_name": "Apples", "product_quantity": -1, "unit_price": 3.0}],
    [{"product_name": "Apples", "product_quantity": 1.5, "unit_price": 3.0}],
    [{"product_name": "Apples", "product_quantity": True, "unit_price": 3.0}],
    ["Apples"],
])
def test_checkout_rejects_invalid_products(s3_bucket, sqs_queue, products):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "products": products})
    assert result["code"] == "invalid_products"
    assert _queue_is_empty(sqs_queue)


@pytest.mark.parametrize("donation", [501, -1, "abc", True, "1e9"])
def test_checkout_rejects_invalid_donation(s3_bucket, sqs_queue, donation):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    result = checkout({**make_checkout_body(), "donation": donation})
    assert result["code"] == "invalid_donation"
    assert _queue_is_empty(sqs_queue)


@pytest.mark.parametrize("donation", [0, 5, 2.5, 500, "2.00"])
def test_checkout_accepts_valid_donation(s3_bucket, sqs_queue, donation):
    _open_store(s3_bucket)

    from routes.checkout import checkout
    assert checkout({**make_checkout_body(), "donation": donation})["ok"] is True


def _put_store_config(s3_bucket, **changes):
    config = json.loads(s3_bucket.get_object(Bucket="panpan-test-content", Key="store_config.json")["Body"].read())
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="store_config.json",
        Body=json.dumps({**config, **changes}).encode(),
    )


def test_checkout_stamps_service_fee_from_config(s3_bucket, sqs_queue):
    _open_store(s3_bucket)
    _put_store_config(s3_bucket, serviceFee=5.5)

    from routes.checkout import checkout
    checkout({**make_checkout_body(), "service_fee": 0})
    assert _queued_order(sqs_queue)["service_fee"] == 5.5


def test_checkout_limits_come_from_store_config(s3_bucket, sqs_queue):
    _open_store(s3_bucket)
    _put_store_config(s3_bucket, campaigns=[{"id": "tip", "enabled": True, "max": 10}])

    from routes.checkout import checkout
    assert checkout({**make_checkout_body(), "tip": 11})["code"] == "invalid_tip"
    # Donation campaign was removed from the config, so only $0 is allowed
    assert checkout({**make_checkout_body(), "donation": 1})["code"] == "invalid_donation"
