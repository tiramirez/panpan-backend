import json
import urllib.parse
import urllib.request

from shared.logger import get_logger
from shared import settings

logger = get_logger(__name__)

class AppScriptError(Exception):
    pass


def fetch_catalog() -> list:
    """Fetch the raw catalog rows from the Google Apps Script web app."""
    try:
        base_url = settings.appscript_url()
        token = settings.appscript_token()
    except Exception as e:
        # SettingsError (env var missing) or an SSM error; never include the token
        raise AppScriptError(f"Apps Script URL or token is not configured: {type(e).__name__}") from None

    url = f"{base_url}?{urllib.parse.urlencode({'token': token})}"
    try:
        # urlopen follows Google's 302 redirect to script.googleusercontent.com
        with urllib.request.urlopen(url, timeout=settings.APPSCRIPT_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8")
    except Exception as e:
        # Never log the URL: it carries the token
        raise AppScriptError(f"Apps Script request failed: {type(e).__name__}") from None

    try:
        data = json.loads(raw)["data"]
        rows = json.loads(data) if isinstance(data, str) else data
    except (ValueError, KeyError, TypeError):
        raise AppScriptError("Apps Script returned an unexpected payload") from None

    if not isinstance(rows, list):
        raise AppScriptError("Apps Script payload is not a list")

    logger.info("Fetched %d rows from Apps Script", len(rows))
    return rows


def to_products_list(rows: list) -> tuple:
    """Map Apps Script rows to products_list.json items. Returns (items, skipped)."""
    items = []
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue

        name = str(row.get("product_name") or "").strip()
        try:
            price = float(row.get("price"))
        except (TypeError, ValueError):
            price = None

        if not name or price is None:
            skipped += 1
            continue

        item = {
            "name": name,
            "unit": str(row.get("unit") or "").strip(),
            "price": price,
            "category": str(row.get("category") or "").strip(),
        }
        producer = str(row.get("producer") or "").strip()
        if producer:
            item["producer"] = producer
        items.append(item)

    return items, skipped
