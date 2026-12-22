import sys
import os
import json
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/shared"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../lambdas/admin"))


def test_get_newsletter_returns_stored_content(s3_bucket):
    s3_bucket.put_object(
        Bucket="panpan-test-content",
        Key="newsletter.json",
        Body=json.dumps({"Body": "<p>Hi</p>", "updated_at": "2026-12-20T10:00:00"}).encode(),
    )
    from admin_routes.newsletter import get_newsletter

    result = get_newsletter()

    assert result == {"ok": True, "data": {"Body": "<p>Hi</p>", "updated_at": "2026-12-20T10:00:00"}}


def test_get_newsletter_missing_returns_empty(s3_bucket):
    from admin_routes.newsletter import get_newsletter

    result = get_newsletter()

    assert result == {"ok": True, "data": {"Body": "", "updated_at": None}}


def test_put_newsletter_writes_checkout_compatible_timestamp(s3_bucket):
    from admin_routes.newsletter import put_newsletter, NewsletterRequest

    result = put_newsletter(NewsletterRequest(body="<p>This week</p>"))
    assert result["ok"] is True

    saved = json.loads(
        s3_bucket.get_object(Bucket="panpan-test-content", Key="newsletter.json")["Body"].read()
    )
    assert saved["Body"] == "<p>This week</p>"
    # checkout.py parses it exactly like this
    parsed = datetime.fromisoformat(saved["updated_at"] + "+00:00")
    assert parsed.tzinfo is not None


def test_put_newsletter_rejects_empty_body(s3_bucket):
    from admin_routes.newsletter import put_newsletter, NewsletterRequest

    response = put_newsletter(NewsletterRequest(body="   "))

    assert response.status_code == 400
    assert "Contents" not in s3_bucket.list_objects_v2(Bucket="panpan-test-content")
