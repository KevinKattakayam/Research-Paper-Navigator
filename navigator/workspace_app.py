"""Authenticate before dispatching to a workspace-local research application."""

import re
import secrets
import sqlite3
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.auth import ACTOR, COOKIE, SESSION_SECONDS, AccountStore, InvalidLogin, LoginLimited, WorkspaceAccess

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'",
    "Referrer-Policy": "no-referrer",
}


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024, repr=False)


def _origin(value):
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise RuntimeError("Set RPN_AUTH_ORIGIN to one canonical HTTPS origin.") from None
    if (url.scheme != "https" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", url.hostname or "")
            or url.username or url.password or port == 443
            or value != f"https://{url.hostname}{f':{port}' if port else ''}"):
        raise RuntimeError("Set RPN_AUTH_ORIGIN to one canonical HTTPS origin.")
    return url


def _failure(status, reason):
    return JSONResponse({"detail": reason}, status_code=status, headers=SECURITY_HEADERS)


class WorkspaceRouter:
    def __init__(self, root, registry):
        self.root = root
        self.registry = registry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope)
        identity = scope["path_params"]["workspace_id"]
        session = request.state.identity
        allowed = await run_in_threadpool(self.registry.role, identity, session.actor_id)
        child = self.root.state.children.get(identity) if allowed else None
        if child is None:
            await _failure(404, "Workspace not found.")(scope, receive, send)
            return
        actor = ACTOR.set(session.actor_id)
        try:
            await child(scope, receive, send)
        finally:
            ACTOR.reset(actor)


def create_workspace_app(data_root, public_origin, child_factory, *, workspace_options=None):
    if not data_root or not public_origin:
        raise RuntimeError("Authenticated mode requires RPN_AUTH_ROOT and RPN_AUTH_ORIGIN.")
    origin = _origin(public_origin)
    registry = AccountStore(data_root)
    web = Path(__file__).with_name("web")
    workspace_options = workspace_options or {}

    @asynccontextmanager
    async def lifespan(app):
        registry.verify()
        async with AsyncExitStack() as stack:
            children = {}
            for identity in registry.registered_workspaces():
                options = workspace_options.get(identity, {})
                child = child_factory(
                    registry.corpus_path(identity), workspace=WorkspaceAccess(registry, identity),
                    allowed_hosts=[origin.hostname], **options,
                )
                await stack.enter_async_context(child.router.lifespan_context(child))
                children[identity] = child
            app.state.children = children
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security(request: Request, call_next):
        path = request.url.path
        if path not in {"/healthz", "/readyz"}:
            if request.url.scheme != "https" or request.headers.get("host") != origin.netloc:
                return _failure(403, "Use the configured HTTPS origin.")
            unsafe = request.method not in SAFE_METHODS
            if unsafe and request.headers.get("origin") != public_origin:
                return _failure(403, "Request origin is not allowed.")
            if unsafe and path.startswith("/api/account/"):
                length = request.headers.get("content-length", "")
                if (request.headers.get("transfer-encoding") or not re.fullmatch(r"[0-9]{1,5}", length)
                        or int(length) > 4096):
                    return _failure(413, "Account request exceeds the supported size.")
            if path.startswith("/w/") or path.startswith("/api/account/") and path != "/api/account/login":
                token = request.cookies.get(COOKIE)
                session = await run_in_threadpool(registry.session, token)
                if session is None:
                    return _failure(401, "Sign in to continue.")
                request.state.identity = session
                if unsafe and not secrets.compare_digest(
                    request.headers.get("x-rpn-csrf", "").encode(), session.csrf.encode()
                ):
                    return _failure(403, "Request verification failed.")
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[origin.hostname, "localhost", "127.0.0.1"])
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="public_assets")
    app.mount("/w/{workspace_id}", WorkspaceRouter(app, registry), name="workspace")

    @app.get("/")
    def home():
        return FileResponse(web / "account.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        try:
            registry.verify()
        except (OSError, RuntimeError, sqlite3.Error):
            return _failure(503, "Authenticated storage is unavailable.")
        return {"status": "ready"}

    @app.post("/api/account/login")
    def login(credentials: Credentials, request: Request):
        try:
            token = registry.login(credentials.username, credentials.password,
                                   request.client.host if request.client else "", request.cookies.get(COOKIE))
        except InvalidLogin:
            return _failure(401, "Invalid username or password.")
        except LoginLimited:
            response = _failure(429, "Too many sign-in attempts. Try again later.")
            response.headers["Retry-After"] = "300"
            return response
        response = Response(status_code=204)
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="strict", path="/")
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _exc):
        return _failure(422, "The account request was invalid.")

    @app.get("/api/account/session")
    def account(request: Request):
        session = request.state.identity
        return {"username": session.username, "csrf": session.csrf, "expires_at": session.expires_at,
                "workspaces": [row for row in registry.available(session.actor_id) if row["id"] in app.state.children]}

    @app.post("/api/account/logout")
    def logout(request: Request):
        registry.logout(request.cookies.get(COOKIE))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return response

    return app
