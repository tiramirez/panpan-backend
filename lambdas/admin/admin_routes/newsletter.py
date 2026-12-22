import datetime
import json
import os

from boto3 import client
from botocore.exceptions import ClientError
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from shared.s3 import read_json, put_bytes
from shared.logger import get_logger, log_event

router = APIRouter()
logger = get_logger(__name__)

NEWSLETTER_KEY = "newsletter.json"


class NewsletterRequest(BaseModel):
    body: str


@router.get("/newsletter")
def get_newsletter():
    bucket = os.environ["PANPAN_BUCKET_NAME"]
    try:
        data = read_json(client("s3"), bucket, NEWSLETTER_KEY)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            return {"ok": True, "data": {"Body": "", "updated_at": None}}
        logger.exception("Error reading newsletter: %s", e)
        return JSONResponse(status_code=500, content={"ok": False, "error": "Error reading newsletter"})

    return {"ok": True, "data": {"Body": data.get("Body", ""), "updated_at": data.get("updated_at")}}


@router.put("/newsletter")
def put_newsletter(request: NewsletterRequest):
    if not request.body.strip():
        return JSONResponse(status_code=400, content={"ok": False, "error": "Newsletter body is empty"})

    # Naive UTC timestamp: checkout.py parses it as fromisoformat(updated_at + "+00:00")
    data = {"Body": request.body, "updated_at": datetime.datetime.now().isoformat()}
    try:
        bucket = os.environ["PANPAN_BUCKET_NAME"]
        put_bytes(client("s3"), bucket, NEWSLETTER_KEY, json.dumps(data, indent=2).encode("utf-8"))
    except Exception as e:
        logger.exception("Error saving newsletter: %s", e)
        return JSONResponse(status_code=500, content={"ok": False, "error": "Error saving newsletter"})

    log_event(logger, "newsletter_updated")
    return {"ok": True, "data": data}
