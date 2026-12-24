import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/api"))

import pytest

from shared.store_config import StoreConfigError, load_store_config, service_fee_of, store_status

BUCKET = "panpan-test-content"
EXAMPLE_STORE_CONFIG = os.path.join(os.path.dirname(__file__), "../../config/store_config.example.json")

UTC = timezone.utc
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _ts(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def test_store_status_open_within_open_days():
    status = store_status(_ts(NOW - timedelta(days=3, hours=23)), 3, now=NOW)
    assert status["isOpen"] is True
    assert status["daysSinceUpdate"] == 3


def test_store_status_closed_after_open_days():
    status = store_status(_ts(NOW - timedelta(days=4)), 3, now=NOW)
    assert status["isOpen"] is False


def test_store_status_closes_at_matches_rule():
    updated = NOW - timedelta(days=1)
    status = store_status(_ts(updated), 3, now=NOW)
    closes_at = datetime.fromisoformat(status["closesAt"])
    assert store_status(_ts(updated), 3, now=closes_at - timedelta(seconds=1))["isOpen"] is True
    assert store_status(_ts(updated), 3, now=closes_at)["isOpen"] is False


def test_store_status_without_newsletter():
    assert store_status(None, 3, now=NOW)["isOpen"] is False


def test_load_store_config_reads_bucket(s3_bucket, store_config):
    with open(EXAMPLE_STORE_CONFIG) as f:
        assert load_store_config(s3_bucket, BUCKET) == json.load(f)


@pytest.mark.parametrize("body,message", [
    (None, "does not exist"),
    ("[]", "JSON object"),
    ('{"serviceFee": 4}', "missing keys: storeOpenDays, schedule, pickup, contactEmail, email, campaigns"),
])
def test_load_store_config_fails_loudly(s3_bucket, store_config, body, message):
    if body is None:
        s3_bucket.delete_object(Bucket=BUCKET, Key="store_config.json")
    else:
        s3_bucket.put_object(Bucket=BUCKET, Key="store_config.json", Body=body.encode())
    with pytest.raises(StoreConfigError, match=message):
        load_store_config(s3_bucket, BUCKET)


def test_get_config_endpoint_without_config(s3_bucket, store_config):
    s3_bucket.delete_object(Bucket=BUCKET, Key="store_config.json")

    from routes.config import get_config
    assert get_config().status_code == 500


def test_service_fee_of():
    assert service_fee_of({"service_fee": 5.5}, {"serviceFee": 4}) == 5.5
    assert service_fee_of({}, {"serviceFee": 4}) == 4.0


def test_get_config_endpoint(s3_bucket, store_config):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"updated_at": _ts(datetime.now(tz=UTC) - timedelta(days=1))}).encode(),
    )

    from routes.config import get_config
    result = get_config()
    assert result["ok"] is True
    data = result["data"]
    with open(EXAMPLE_STORE_CONFIG) as f:
        assert data["serviceFee"] == json.load(f)["serviceFee"]
    assert data["store"]["isOpen"] is True
    assert set(data["store"]) == {"isOpen", "menuVersion", "closesAt"}
