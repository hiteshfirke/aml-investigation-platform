from fastapi import Depends, HTTPException, Request


def require_json(request: Request) -> None:
    """State-changing requests must be JSON.

    A cross-site HTML form or simple fetch can POST without a CORS preflight, so CORS
    alone does not stop another website from triggering these endpoints (some of which
    run models or spend API credit). Requiring application/json forces a preflight,
    which the explicit CORS origin list refuses for unknown sites.
    """
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")


STATE_CHANGING = [Depends(require_json)]
