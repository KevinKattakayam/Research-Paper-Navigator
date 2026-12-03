"""Fixture-only startup and readiness probe. It accepts no documents over HTTP."""

import concurrent.futures
import errno
import json
import mmap
import os
import resource
import selectors
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from navigator.pdf_confinement import confine

FIXTURE = Path("/app/fixture.pdf")
ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
MEMORY = 160 * 1024 * 1024


def child(action):
    # Import and allocate trusted code before entering the same boundary used by PDFium.
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    confine()
    if action == "isolation":
        def denied(operation):
            try:
                operation()
            except OSError as error:
                return error.errno in (errno.EPERM, errno.EACCES)
            return False
        return all((
            denied(lambda: open("/etc/hosts", "rb").close()),
            denied(lambda: os.open("/tmp/rpn-probe-write", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)),
            denied(lambda: socket.socket().close()),
            denied(os.fork),
        ))
    if action == "memory":
        try:
            with mmap.mmap(-1, MEMORY * 2):
                return False
        except OSError as error:
            return error.errno == errno.ENOMEM
    if action == "cpu":
        while True:
            pass
    if action == "timeout":
        print("ready", flush=True)
        signal.pause()
    return False


@contextmanager
def scratch():
    location = Path("/tmp")
    before = set(location.glob("rpn-probe-*"))
    with TemporaryDirectory(prefix="rpn-probe-", dir=location) as directory:
        yield Path(directory)
    if set(location.glob("rpn-probe-*")) != before:
        raise RuntimeError("Temporary-file cleanup failed.")


def check(fixture=FIXTURE):
    def execute(*args, **options):
        return subprocess.run([sys.executable, "-m", *args], env=ENV, stderr=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, check=False, **options)

    def guarded(action, seconds=20):
        return execute("evaluation.render_pdf_confinement", action, timeout=seconds).returncode

    data = fixture.read_bytes()
    parser_slot = Lock()

    def parse(source):
        # The staged ingestion worker permits only one active parse. Concurrent
        # requests wait for that slot and keep the same per-process deadline.
        with parser_slot:
            return execute("evaluation.pdfium_probe", "manifest", input=source, timeout=10)

    with scratch() as directory:
        (directory / "scratch").write_text("temporary fixture")
        if guarded("isolation") != 0 or guarded("memory") != 0 or guarded("cpu", 25) != -signal.SIGKILL:
            raise RuntimeError("Parser process restrictions did not pass.")
        with subprocess.Popen([sys.executable, "-m", "evaluation.render_pdf_confinement", "timeout"],
                              env=ENV, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                with selectors.DefaultSelector() as ready:
                    ready.register(process.stdout, selectors.EVENT_READ)
                    if not ready.select(timeout=25) or process.stdout.read(6) != b"ready\n":
                        raise RuntimeError("The confined child had not reached its timeout test.")
                try:
                    process.wait(timeout=1)
                    raise RuntimeError("The timeout fixture exited before the deadline.")
                except subprocess.TimeoutExpired:
                    process.kill()
                    if process.wait(timeout=5) != -signal.SIGKILL:
                        raise RuntimeError("The timed-out process was not killed and reaped.")
            finally:
                if process.poll() is None:
                    process.kill()
        try:
            malformed = parse(b"%PDF-1.4\nThis file has no document structure.\n")
            if malformed.returncode == 0 or malformed.stdout:
                raise RuntimeError("Malformed fixture produced evidence.")
            malformed_outcome = "rejected"
        except subprocess.TimeoutExpired as error:
            if error.stdout:
                raise RuntimeError("Malformed fixture produced partial evidence.") from None
            malformed_outcome = "terminated_at_deadline"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(parse, (data, data)))
        manifests = [json.loads(result.stdout) for result in results if result.returncode == 0]
        if len(manifests) != 2 or manifests[0] != manifests[1] or not manifests[0]["passages"]:
            raise RuntimeError("Concurrent fixture processing did not yield identical source evidence.")
    return {"status": "passed", "filesystem": True, "network": True, "process": True,
            "memory": True, "cpu": True, "timeout": True, "malformed": malformed_outcome,
            "temporary_cleanup": True, "concurrency": 2}


def serve():
    report = json.dumps(check()).encode()

    class Report(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/", "/readyz"):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(report)))
            self.end_headers()
            self.wfile.write(report)

    with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), Report) as server:
        server.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        raise SystemExit(0 if child(sys.argv[1]) else 1)
    serve()
