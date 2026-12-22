from fastapi import HTTPException, Request

from shared.logger import get_logger, log_event

logger = get_logger(__name__)


def require_admin(request: Request) -> dict:
    """Defense in depth: API Gateway's JWT authorizer already validated the token.
    Reject any request that reaches this Lambda without authorizer claims
    (misconfigured route, direct invoke, etc.)."""
    event = request.scope.get("aws.event") or {}
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims")
    )
    if not claims:
        logger.warning("Rejected admin request without JWT claims: %s", request.url.path)
        raise HTTPException(status_code=401, detail="Unauthorized")

    log_event(
        logger,
        "admin_request",
        path=request.url.path,
        sub=claims.get("sub"),
        username=claims.get("username"),
        client_id=claims.get("client_id"),
    )
    return claims
