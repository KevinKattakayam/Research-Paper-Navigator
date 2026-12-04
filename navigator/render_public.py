"""Credential-free public landing and same-origin account availability pages."""

import os

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.cloud_account import WEB, account_page
from navigator.workspace_app import SECURITY_HEADERS, _origin

def create_public_app(host):
    _origin(f"https://{host}")
    landing = (WEB / "cloud_landing.html").read_text(encoding="utf-8")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host])

    @app.middleware("http")
    async def restrict_public_requests(request: Request, call_next):
        if request.method not in {"GET", "HEAD"}:
            return Response(status_code=405, headers={**SECURITY_HEADERS, "Allow": "GET, HEAD"})
        if request.headers.get("transfer-encoding") or request.headers.get("content-length") not in (None, "0"):
            return Response(status_code=413, headers=SECURITY_HEADERS)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if host.endswith(".onrender.com"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/")
    def index():
        return HTMLResponse(landing)

    @app.get("/workspace")
    def workspace():
        return RedirectResponse("/sign-in", status_code=303)

    @app.get("/sign-in")
    def sign_in():
        return HTMLResponse(account_page(signup=False, enabled=False))

    @app.get("/create-account")
    def create_account():
        return HTMLResponse(account_page(signup=True, enabled=False))

    @app.get("/readyz")
    def ready():
        return {"status": "ready"}

    app.mount("/cloud-assets", StaticFiles(directory=WEB / "cloud_assets"), name="cloud-assets")
    return app


def main():
    host = os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "localhost"
    uvicorn.run(create_public_app(host), host="0.0.0.0",
                port=int(os.environ.get("PORT", "10000")), proxy_headers=False,
                access_log=False, limit_concurrency=8, timeout_keep_alive=3,
                timeout_graceful_shutdown=10)


if __name__ == "__main__":
    main()
