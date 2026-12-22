import importlib.util
import sys
import os

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/shared"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/admin"))


def _import_admin_app():
    handler_path = os.path.join(os.path.dirname(__file__), "../../lambdas/admin/handler.py")
    spec = importlib.util.spec_from_file_location("admin_handler", handler_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


def _client(event):
    app = _import_admin_app()

    # Mangum exposes the raw Lambda event as scope["aws.event"]; emulate it here.
    async def asgi(scope, receive, send):
        scope["aws.event"] = event
        await app(scope, receive, send)

    return TestClient(asgi)


def test_rejects_request_without_jwt_claims():
    response = _client({"requestContext": {}}).get("/admin/weekly-orders", params={"week": "2026-25"})
    assert response.status_code == 401


def test_rejects_update_without_jwt_claims():
    response = _client({}).post("/admin/update-products", json={"dry_run": True})
    assert response.status_code == 401


def test_rejects_newsletter_put_without_jwt_claims():
    response = _client({}).put("/admin/newsletter", json={"body": "x"})
    assert response.status_code == 401


def test_allows_request_with_jwt_claims(s3_bucket):
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"sub": "abc", "client_id": "frontend"}}}}}
    response = _client(event).put("/admin/newsletter", json={"body": "<p>Hello</p>"})
    assert response.status_code == 200
    assert response.json()["ok"] is True
