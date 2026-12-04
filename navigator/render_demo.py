"""Single-process, read-only portfolio profile for a disposable Render service."""

import argparse
import json
import os
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import Annotated

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator import reports
from navigator.admin import provision_workspace
from navigator.auth import AccountStore
from navigator.store import Corpus
from navigator.workspace_app import SECURITY_HEADERS, _origin, create_workspace_app

WEB = Path(__file__).with_name("web")
MAX_SEED_BYTES = 4 * 1024 * 1024


def load_snapshot(directory, path):
    files = [item for item in directory.iterdir() if item.is_file()]
    if sum(file.stat().st_size for file in files) > MAX_SEED_BYTES:
        raise RuntimeError("Synthetic snapshot exceeds its demo size limit.")
    corpus_file = directory / "evidence.sqlite3"
    path.touch(mode=0o600, exist_ok=True)
    copyfile(corpus_file, path)
    sample = json.loads((directory / "sample.json").read_text(encoding="utf-8"))
    previews = {file.stem: file.read_bytes() for file in files if file.suffix == ".png"}
    if not previews or not set(sample["sources"]).issubset(previews):
        raise RuntimeError("Synthetic snapshot is missing evidence previews.")
    return sample, previews


def sample_app(path=None, *, host, snapshot=None, page_path=None):
    @asynccontextmanager
    async def lifespan(app):
        with TemporaryDirectory(prefix="rpn-demo-") as directory:
            db_path = path if path is not None else Path(directory) / "sample.sqlite3"
            app.state.corpus = Corpus(db_path)
            if snapshot is None:
                from navigator.demo_seed import seed

                app.state.sample, app.state.previews = seed(db_path)
            else:
                app.state.sample, app.state.previews = load_snapshot(snapshot, db_path)
            app.state.corpus.ready()
            files = db_path.parent.glob(db_path.name + "*")
            if sum(file.stat().st_size for file in files) + sum(map(len, app.state.previews.values())) > MAX_SEED_BYTES:
                raise RuntimeError("Synthetic corpus exceeds its demo size limit.")
            yield

    app = FastAPI(lifespan=lifespan, openapi_url=None, docs_url=None, redoc_url=None)
    app.router.redirect_slashes = False
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host])

    @app.middleware("http")
    async def response_policy(request: Request, call_next):
        if request.headers.get("transfer-encoding") or request.headers.get("content-length") not in (None, "0"):
            return Response(status_code=413, headers=SECURITY_HEADERS)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if host.endswith(".onrender.com"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/")
    def page():
        return FileResponse(page_path if page_path else WEB / "demo.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def readiness():
        app.state.corpus.ready()
        return {"status": "ready"}

    @app.get("/demo/sample")
    def sample():
        return app.state.sample

    @app.get("/demo/search")
    def search(q: Annotated[str, Query(min_length=1, max_length=160)]):
        return [row for row in app.state.corpus.search(q, None, None, 6) if row["id"] in app.state.previews]

    @app.get("/demo/evidence/{identity}")
    def evidence(identity: str):
        if identity not in app.state.previews:
            raise HTTPException(404, "Sample citation not found.")
        passage = app.state.corpus.get_passage(identity)
        if passage is None:
            raise HTTPException(404, "Sample citation not found.")
        if page_path is None:
            return passage
        paper = app.state.corpus.get_paper(passage["paper_id"])
        if paper is None:
            raise HTTPException(404, "Sample paper not found.")
        return {**passage, "filename": paper["filename"]}

    @app.get("/demo/evidence/{identity}/page.png")
    def preview(identity: str):
        if identity not in app.state.previews:
            raise HTTPException(404, "Sample citation not found.")
        return Response(app.state.previews[identity], media_type="image/png")

    @app.get("/demo/report/{kind}")
    def export(kind: reports.Format):
        data, media = reports.export(app.state.sample["report"], kind)
        return Response(data, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="synthetic-evidence-brief.{kind}"'})

    if page_path is None:
        app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
    return app


def create_demo(host, password=None, auth_root=None, *, snapshot=None):
    _origin(f"https://{host}")
    if ":" in host:
        raise ValueError("Use a bare demo hostname.")
    if password is None:
        return sample_app(host=host, snapshot=snapshot)
    if not auth_root:
        raise ValueError("Authenticated demo requires private ephemeral storage.")
    registry = AccountStore(auth_root)
    registry.initialize()
    registry.create_account("recruiter", password)
    provision_workspace(registry, "recruiter", "Synthetic research demonstration")
    return create_workspace_app(
        auth_root, f"https://{host}", lambda path, **_: sample_app(path, host=host, snapshot=snapshot),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    host = os.environ.get("RENDER_EXTERNAL_HOSTNAME") or os.environ.get("RPN_DEMO_HOST")
    if not host:
        raise SystemExit("Set RPN_DEMO_HOST or use the Render-assigned hostname.")
    password = os.environ.get("RPN_DEMO_PASSWORD")
    trusted = os.environ.get("FORWARDED_ALLOW_IPS", "").strip()
    if password is not None:
        if not trusted:
            raise SystemExit("Invite-only mode requires explicit trusted HTTPS proxy IPs.")
        for address in trusted.split(","):
            ip_address(address.strip())
    with TemporaryDirectory(prefix="rpn-demo-auth-") as auth_root:
        app = create_demo(host, password, auth_root, snapshot=args.snapshot)
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                    workers=1, limit_concurrency=8, timeout_keep_alive=3, timeout_graceful_shutdown=10,
                    proxy_headers=password is not None, forwarded_allow_ips=trusted, access_log=False)


if __name__ == "__main__":
    main()
