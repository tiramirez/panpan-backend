
from boto3 import client
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from shared.store_config import load_store_state
from shared.logger import get_logger
from shared import settings

router = APIRouter()
logger = get_logger(__name__)


@router.get("/config")
def get_config():
    try:
        bucket = settings.bucket_name()
        config, status = load_store_state(client("s3"), bucket)
        store = {k: status[k] for k in ("isOpen", "menuVersion", "closesAt")}
        return {"ok": True, "data": {**config, "store": store}}
    except Exception as e:
        logger.exception("Error loading store config: %s", e)
        return JSONResponse(status_code=500, content={"ok": False, "error": "Error loading store config"})
