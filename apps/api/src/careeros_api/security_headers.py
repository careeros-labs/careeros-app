"""Security and cache headers on every answer: a strict CSP, no sniffing, no framing, HSTS."""

import base64
import hashlib
import re
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

YEAR = 31536000
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL)


def inline_script_hashes(web_dir: Path | None) -> list[str]:
    """React Router's SPA build puts a few small inline scripts in index.html. The CSP allows
    exactly those, by hash, read from the build the server really serves."""
    if web_dir is None:
        return []
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    return [
        f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'"
        for script in INLINE_SCRIPT.findall(html)
    ]


def cache_rule(path: str, status: int) -> str:
    if path.startswith(("/api/", "/auth/")):
        return "no-store"  # answers can carry user data
    if path.startswith("/assets/") and status == 200:
        return f"public, max-age={YEAR}, immutable"  # file names change with their content
    return "no-cache"  # index.html: always ask, so a new deploy shows at once


class SecurityHeaders:
    """Plain ASGI middleware (not BaseHTTPMiddleware), so streamed answers stay streamed."""

    def __init__(self, app: ASGIApp, *, env: str, web_dir: Path | None) -> None:
        self.app = app
        script_src = " ".join(["'self'", *inline_script_hashes(web_dir)])
        csp = (
            f"default-src 'self'; script-src {script_src}; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; object-src 'none'; "
            # Page code may not write HTML or script URLs into the DOM. Named Trusted Types
            # policies: service-worker (allows only /sw.js). SafeHtml's policy joins it here.
            "require-trusted-types-for 'script'; trusted-types service-worker"
        )
        if env != "dev":
            csp += "; upgrade-insecure-requests"
        self.headers = {
            "content-security-policy": csp,
            "x-content-type-options": "nosniff",
            "x-frame-options": "DENY",
            # Not no-referrer: that would send "Origin: null" on our own POSTs. Sign-in tokens
            # travel in the URL fragment, which is never sent.
            "referrer-policy": "strict-origin-when-cross-origin",
            "permissions-policy": "camera=(), microphone=(), geolocation=()",
            "cross-origin-opener-policy": "same-origin",
        }
        if env != "dev":
            self.headers["strict-transport-security"] = f"max-age={YEAR}"
        # The dev-only API docs pages load their scripts from a CDN.
        self.no_csp = ("/docs", "/docs/oauth2-redirect", "/redoc") if env == "dev" else ()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                # A header the route set itself wins (the OAuth consent page has its own CSP).
                present = {name.lower() for name, _ in headers.raw}
                defaults = {**self.headers, "cache-control": cache_rule(path, message["status"])}
                if path in self.no_csp:
                    del defaults["content-security-policy"]
                for name, value in defaults.items():
                    if name.encode("latin-1") not in present:
                        headers.append(name, value)
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            if started:
                raise
            # The outer error handler would answer without these headers. Answer here with a plain
            # body (no details), then re-raise so the server still logs the error.
            error = PlainTextResponse("Internal Server Error", status_code=500)
            await error(scope, receive, send_with_headers)
            raise
