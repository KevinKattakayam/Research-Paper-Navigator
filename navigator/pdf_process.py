"""Bounded interface to the PDF subprocess, with no inherited API credentials."""

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryFile
from threading import BoundedSemaphore
from time import monotonic

from pydantic import TypeAdapter

from navigator.pdf import BBox, InvalidPDF, OCRConfig, Paper
from navigator.pdf_worker import MAX_WORKER_OUTPUT

PDF_SLOTS = BoundedSemaphore(2)
PDF_WALL_SECONDS = 30.0
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAPER_TYPE = TypeAdapter(Paper)


class WorkerFailure(RuntimeError):
    """A retryable PDF worker termination."""


class WorkerCancelled(WorkerFailure):
    """The caller cancelled PDF processing."""


def _run(
    data: bytes, command: list[str], *, timeout: float = PDF_WALL_SECONDS,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    deadline = monotonic() + timeout
    if cancelled and cancelled():
        raise WorkerCancelled("PDF processing was cancelled.")
    if not PDF_SLOTS.acquire(timeout=min(timeout, 1.0)):
        raise WorkerFailure("PDF processing is busy. Please try again.")
    try:
        with TemporaryFile() as output, subprocess.Popen(
            [sys.executable, "-m", "navigator.pdf_worker", *command],
            cwd=PROJECT_ROOT,
            env={"PATH": "/usr/bin:/bin", "OMP_THREAD_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL,
        ) as process:
            try:
                pending = data
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise WorkerFailure("PDF processing exceeded the time limit.")
                    if cancelled and cancelled():
                        raise WorkerCancelled("PDF processing was cancelled.")
                    try:
                        process.communicate(input=pending, timeout=min(remaining, 0.2))
                        break
                    except subprocess.TimeoutExpired:
                        pending = None
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if process.returncode != 0:
                raise WorkerFailure("The PDF worker failed or exceeded its resource limits.")
            output.seek(0)
            result = output.read(MAX_WORKER_OUTPUT + 1)
            if len(result) > MAX_WORKER_OUTPUT:
                raise WorkerFailure("The PDF worker exceeded the output limit.")
            return result
    except OSError as exc:
        raise WorkerFailure("The PDF worker could not be started.") from exc
    finally:
        PDF_SLOTS.release()


def extract_in_worker(
    data: bytes, ocr: OCRConfig | None = None, *, cancelled: Callable[[], bool] | None = None,
) -> Paper:
    args = ["extract"]
    if ocr:
        args.extend((ocr.language, str(ocr.tessdata.resolve())))
    result = _run(data, args, cancelled=cancelled)
    try:
        value = json.loads(result)
        if isinstance(value, dict) and isinstance(value.get("error"), str):
            raise InvalidPDF(value["error"])
        return PAPER_TYPE.validate_python(value)
    except InvalidPDF:
        raise
    except ValueError as exc:
        raise WorkerFailure("The PDF worker returned invalid output.") from exc


def render_in_worker(data: bytes, page: int, bbox: BBox) -> bytes:
    result = _run(data, ["render", str(page), *map(str, bbox)])
    if not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise WorkerFailure("The PDF worker did not render an image.")
    return result
