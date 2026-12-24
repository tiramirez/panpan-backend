import datetime
import json
from typing import Optional

from boto3 import client
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from admin_routes.appscript import AppScriptError, fetch_catalog, to_products_list
from shared.s3 import put_bytes
from shared.logger import get_logger, log_event
from shared import settings

router = APIRouter()
logger = get_logger(__name__)


class UpdateProductsRequest(BaseModel):
    dry_run: bool = False


@router.post("/update-products")
def update_products(body: Optional[UpdateProductsRequest] = None):
    dry_run = body.dry_run if body else False

    try:
        rows = fetch_catalog()
    except AppScriptError as e:
        logger.error("Catalog sync failed: %s", e)
        return JSONResponse(status_code=502, content={"ok": False, "error": str(e)})

    items, skipped = to_products_list(rows)
    if not items:
        logger.warning("Catalog sync produced no valid items (skipped=%d)", skipped)
        return JSONResponse(
            status_code=422,
            content={"ok": False, "error": "No valid products in the sheet", "skipped": skipped},
        )

    if dry_run:
        return {"ok": True, "dry_run": True, "count": len(items), "skipped": skipped, "items": items}

    try:
        bucket = settings.bucket_name()
        data = json.dumps({
            "Items": items,
            "updated_at": datetime.datetime.now().isoformat(),
        }, indent=2).encode("utf-8")
        put_bytes(client("s3"), bucket, settings.PRODUCTS_KEY, data)
    except Exception as e:
        logger.exception("Error saving products_list.json: %s", e)
        return JSONResponse(status_code=500, content={"ok": False, "error": "Error saving products"})

    log_event(logger, "menu_updated", count=len(items), skipped=skipped)
    return {"ok": True, "dry_run": False, "count": len(items), "skipped": skipped, "items": items}
