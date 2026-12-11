"""CSRF protection for cookie-authenticated state-changing requests.

Production runs with ``COOKIE_SAMESITE=none`` (frontend on Vercel, backend on
another host), so browsers attach the session cookie to cross-site requests.
Endpoints that take a JSON body are already safe: a ``<form>`` cannot set
``Content-Type: application/json``, and a ``fetch`` with that content type
triggers a CORS preflight that ``CORSMiddleware`` rejects. Bodyless POSTs are
*simple* requests, so no preflight happens and a third-party page can trigger
them with a plain ``<form>``.

This middleware closes that gap by requiring the ``Origin`` header of unsafe
methods to match a trusted origin. Browsers always send ``Origin`` on
cross-site unsafe requests and cannot be made to omit it, so an absent
``Origin`` means a non-browser client (curl, mobile app, tests) and is allowed.
"""

import logging
import re

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import Settings, get_settings

logger = logging.getLogger("app.csrf")

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _same_origin(request: Request, origin: str) -> bool:
    """True when ``origin`` matches the host the request was addressed to."""
    host = request.headers.get("host")
    if not host:
        return False
    # Behind a TLS-terminating proxy the scheme arrives in a header.
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    return origin == f"{scheme}://{host}"


def is_trusted_origin(origin: str, request: Request, settings: Settings) -> bool:
    """Whether ``origin`` may issue state-changing requests."""
    if origin in settings.cors_origin_list:
        return True
    if _same_origin(request, origin):
        return True
    pattern = settings.cors_origin_regex_or_none
    if pattern is not None and re.fullmatch(pattern, origin):
        return True
    return False


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """Reject unsafe cross-site requests that carry no trusted ``Origin``."""

    async def dispatch(self, request: Request, call_next):
        if request.method in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            # No Origin => not a browser cross-site request; nothing to forge.
            if origin is not None and not is_trusted_origin(
                origin, request, get_settings()
            ):
                logger.warning(
                    "blocked cross-site %s %s from origin %s",
                    request.method,
                    request.url.path,
                    origin,
                )
                return JSONResponse(
                    status_code=403, content={"detail": "跨站请求被拒绝"}
                )
        return await call_next(request)
