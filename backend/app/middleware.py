"""Protections for a local, single-user API.

CareerPilot listens on 127.0.0.1 only, but a web page open in your browser can still try to
talk to it. These checks stop that:

* **Host check.** Requests must be addressed to a local name (127.0.0.1, localhost). A website
  that points its own domain at 127.0.0.1 (DNS rebinding) sends its own name as the Host and is
  refused, so it can't read your data.
* **Origin check.** Requests that change data (POST, PUT, PATCH, DELETE) sent by a browser must
  come from a page on a local address. Another website can't upload, delete or edit anything,
  even with a plain form post that skips the CORS preflight.
* **Response headers.** API responses aren't cached, can't be framed or embedded by other
  sites, and aren't sniffed as other content types.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger("careerpilot.security")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; sandbox",
}


def _host_name(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):  # [::1]:8000
        return host[1 : host.find("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def install_security(app: FastAPI, allowed_hosts: list[str]) -> None:
    hosts = {h.strip().lower().strip("[]") for h in allowed_hosts if h.strip()}

    @app.middleware("http")
    async def _protect(request: Request, call_next):
        host = _host_name(request.headers.get("host", ""))
        if host not in hosts:
            logger.warning("request_refused reason=host")
            return _error(
                400, "invalid_host", "This address isn't allowed. Open CareerPilot at 127.0.0.1 or localhost."
            )

        if request.method in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None:
                origin_host = (urlsplit(origin).hostname or "").lower() if origin != "null" else ""
                if origin_host not in hosts:
                    logger.warning("request_refused reason=origin")
                    return _error(
                        403,
                        "forbidden_origin",
                        "Changes can only be made from CareerPilot itself, not from another website.",
                    )

        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            for name, value in API_HEADERS.items():
                response.headers.setdefault(name, value)
            response.headers.setdefault("Cache-Control", "no-store")
        return response
