import sys
import os
import io
import json
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/shared"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/admin"))


SHEET_ROWS = [
    {"producer": "Farm A", "product_name": " Apples ", "category": "Produce", "unit": "each", "price": 3},
    {"producer": "", "product_name": "Oranges", "category": "Produce", "unit": "lb", "price": "2.50"},
    {"producer": "Farm B", "product_name": "", "category": "Produce", "unit": "each", "price": 1},
    {"producer": "Farm B", "product_name": "Pears", "category": "Produce", "unit": "each", "price": "n/a"},
]


@pytest.fixture(autouse=True)
def appscript_env(monkeypatch):
    monkeypatch.setenv("PANPAN_APPSCRIPT_URL", "https://script.google.com/macros/s/test/exec")
    monkeypatch.setenv("PANPAN_APPSCRIPT_TOKEN", "secret-token")


def _appscript_response(rows):
    # Apps Script double-encodes: {"data": "<json string>"}
    return io.BytesIO(json.dumps({"data": json.dumps(rows)}).encode("utf-8"))


def _s3_keys(s3_bucket):
    return [o["Key"] for o in s3_bucket.list_objects_v2(Bucket="panpan-test-content").get("Contents", [])]


def test_to_products_list_maps_and_skips_invalid_rows():
    from admin_routes.appscript import to_products_list

    items, skipped = to_products_list(SHEET_ROWS)

    assert skipped == 2
    assert items == [
        {"name": "Apples", "unit": "each", "price": 3.0, "category": "Produce", "producer": "Farm A"},
        {"name": "Oranges", "unit": "lb", "price": 2.5, "category": "Produce"},
    ]


def test_fetch_catalog_sends_token_and_parses_payload():
    from admin_routes.appscript import fetch_catalog

    with patch("urllib.request.urlopen", return_value=_appscript_response(SHEET_ROWS)) as urlopen:
        rows = fetch_catalog()

    assert rows == SHEET_ROWS
    assert "token=secret-token" in urlopen.call_args.args[0]


def test_dry_run_does_not_write(s3_bucket):
    from admin_routes.update_products import update_products, UpdateProductsRequest

    with patch("urllib.request.urlopen", return_value=_appscript_response(SHEET_ROWS)):
        result = update_products(UpdateProductsRequest(dry_run=True))

    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["count"] == 2
    assert result["skipped"] == 2
    assert "products_list.json" not in _s3_keys(s3_bucket)


def test_save_writes_products_list(s3_bucket):
    from admin_routes.update_products import update_products

    with patch("urllib.request.urlopen", return_value=_appscript_response(SHEET_ROWS)):
        result = update_products(None)

    assert result["ok"] is True
    assert result["count"] == 2

    saved = json.loads(
        s3_bucket.get_object(Bucket="panpan-test-content", Key="products_list.json")["Body"].read()
    )
    assert [i["name"] for i in saved["Items"]] == ["Apples", "Oranges"]
    assert "updated_at" in saved


def test_appscript_failure_returns_502(s3_bucket):
    from admin_routes.update_products import update_products

    with patch("urllib.request.urlopen", side_effect=TimeoutError()):
        response = update_products(None)

    assert response.status_code == 502
    body = json.loads(response.body)
    assert "secret-token" not in body["error"]
    assert "products_list.json" not in _s3_keys(s3_bucket)


def test_missing_config_returns_502(s3_bucket, monkeypatch):
    from admin_routes.update_products import update_products

    monkeypatch.delenv("PANPAN_APPSCRIPT_TOKEN")
    response = update_products(None)

    assert response.status_code == 502


def test_empty_catalog_returns_422_and_does_not_write(s3_bucket):
    from admin_routes.update_products import update_products

    with patch("urllib.request.urlopen", return_value=_appscript_response([{"product_name": ""}])):
        response = update_products(None)

    assert response.status_code == 422
    assert "products_list.json" not in _s3_keys(s3_bucket)
