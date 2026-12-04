"""Render entry point for isolated, temporary workspaces on an authored corpus."""

import argparse
import asyncio
import os
import re
import secrets
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import monotonic

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.api import WEB, create_app
from navigator.store import Corpus
from navigator.workspace_app import SAFE_METHODS, SECURITY_HEADERS, _failure, _origin

COOKIE = "__Host-rpn-demo"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
MAX_WORKSPACES = 8
SESSION_SECONDS = 45 * 60
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024


@dataclass
class TemporaryWorkspace:
    identity: str
    csrf: str
    deadline: float
    app: FastAPI
    resources: AsyncExitStack
    active_requests: int = 0


def create_render_workspace(snapshot: Path, public_origin: str):
    origin = _origin(public_origin)
    sessions: dict[str, TemporaryWorkspace] = {}
    creation = asyncio.Lock()
    busy = asyncio.Semaphore(3)

    @asynccontextmanager
    async def lifespan(app):
        database = snapshot / "evidence.sqlite3"
        images = sorted(snapshot.glob("*.png"))
        if not images or sum(p.stat().st_size for p in [database, *images]) > MAX_SNAPSHOT_BYTES:
            raise RuntimeError("The reviewed workspace snapshot is missing or exceeds the hosted budget.")
        app.state.previews = {file.stem: file.read_bytes() for file in images}
        Corpus(database).ready()
        with TemporaryDirectory(prefix="rpn-render-sessions-") as directory:
            app.state.storage = Path(directory)
            try:
                yield
            finally:
                for session in sessions.values():
                    await session.resources.aclose()
                sessions.clear()

    app = FastAPI(lifespan=lifespan, openapi_url=None, docs_url=None, redoc_url=None)
    app.router.redirect_slashes = False
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[origin.hostname])

    @app.middleware("http")
    async def security(request, call_next):
        if request.headers.get("host") != origin.netloc:
            return _failure(400, "Invalid host.")
        path = request.url.path
        unsafe = request.method not in SAFE_METHODS
        if unsafe:
            if request.headers.get("origin") != public_origin:
                return _failure(403, "Request origin is not allowed.")
            length = request.headers.get("content-length", "0" if request.method == "DELETE" else "")
            if request.headers.get("transfer-encoding") or not re.fullmatch(r"[0-9]{1,5}", length) or int(length) > 65536:
                return _failure(413, "Request body exceeds the hosted size limit.")
            if int(length) and request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return _failure(415, "Hosted research endpoints accept JSON only.")
        token = request.cookies.get(COOKIE, "")
        session = sessions.get(token) if TOKEN.fullmatch(token) else None
        if session and session.deadline <= monotonic():
            session = None
        request.state.session = session
        if path.startswith("/w/") or path in {"/api/account/session", "/api/account/logout"}:
            if session is None:
                return _failure(401, "Start a new temporary workspace to continue.")
            if unsafe and not secrets.compare_digest(request.headers.get("x-rpn-csrf", "").encode(), session.csrf.encode()):
                return _failure(403, "Request verification failed.")
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/")
    async def home(request: Request):
        session = request.state.session
        if session:
            return RedirectResponse(f"/w/{session.identity}/", status_code=303)
        return FileResponse(WEB / "hosted.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        return {"status": "ready"}

    @app.post("/api/demo/session")
    async def start(request: Request):
        async with creation:
            session = request.state.session
            if session and session in sessions.values():
                return {"url": f"/w/{session.identity}/"}
            expired = [token for token, item in sessions.items()
                       if item.deadline <= monotonic() and item.active_requests == 0]
            for token in expired:
                await sessions.pop(token).resources.aclose()
            if len(sessions) >= MAX_WORKSPACES:
                return _failure(429, "Temporary workspaces are at capacity. Please try again later.")
            identity, token = secrets.token_hex(16), secrets.token_urlsafe(32)
            async with AsyncExitStack() as resources:
                directory = Path(resources.enter_context(TemporaryDirectory(dir=app.state.storage)))
                db = directory / "corpus.sqlite3"
                copyfile(snapshot / "evidence.sqlite3", db)
                child = create_app(db, allowed_hosts=[origin.hostname], hosted_origin=public_origin,
                                   hosted_previews=app.state.previews)
                await resources.enter_async_context(child.router.lifespan_context(child))
                sessions[token] = TemporaryWorkspace(identity, secrets.token_urlsafe(32),
                                                       monotonic() + SESSION_SECONDS, child, resources.pop_all())
        response = JSONResponse({"url": f"/w/{identity}/"}, status_code=201)
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="strict", path="/")
        return response

    @app.get("/api/account/session")
    async def active_session(request: Request):
        session = request.state.session
        return {"csrf": session.csrf, "hosted": True,
                "workspaces": [{"id": session.identity, "title": "Temporary research workspace", "role": "visitor"}]}

    @app.post("/api/account/logout")
    async def logout(request: Request):
        async with creation:
            session = request.state.session
            session.deadline = 0
            token = request.cookies[COOKIE]
            if not session.active_requests and token in sessions:
                await sessions.pop(token).resources.aclose()
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return response

    async def workspace(scope, receive, send):
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope)
        session = request.state.session
        if request.path_params["workspace_id"] != session.identity:
            await _failure(404, "Workspace not found.")(scope, receive, send)
            return
        if session.deadline <= monotonic():
            await _failure(401, "The temporary workspace has expired.")(scope, receive, send)
            return
        session.active_requests += 1
        try:
            async with busy:
                await session.app(scope, receive, send)
        finally:
            session.active_requests -= 1

    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
    app.mount("/w/{workspace_id}", workspace)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "127.0.0.1")
    origin = os.environ.get("RPN_DEMO_ORIGIN", f"https://{host}")
    uvicorn.run(create_render_workspace(args.snapshot, origin), host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                workers=1, limit_concurrency=16, timeout_keep_alive=3, timeout_graceful_shutdown=10,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
