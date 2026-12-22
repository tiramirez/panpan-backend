from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from admin_routes import weekly_orders, update_products, newsletter
from admin_routes.auth import require_admin
from shared.logger import get_logger

logger = get_logger(__name__)

app = FastAPI(title="panpan-admin")
logger.info("panpan-admin initializing")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(weekly_orders.router, prefix="/admin", dependencies=[Depends(require_admin)])
app.include_router(update_products.router, prefix="/admin", dependencies=[Depends(require_admin)])
app.include_router(newsletter.router, prefix="/admin", dependencies=[Depends(require_admin)])

handler = Mangum(app, lifespan="off")


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "UNKNOWN")
    path = event.get("rawPath", "UNKNOWN")
    logger.info("Request: %s %s", method, path)
    return handler(event, context)
