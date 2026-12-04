"""Bounded interface to the PDF subprocess, with no inherited API credentials."""

import json
import subprocess
import sys
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryFile
from threading import BoundedSemaphore
from time import monotonic

from pydantic import TypeAdapter

from navigator.pdf import BBox, InvalidPDF, MAX_PDF_BYTES, OCRConfig, Paper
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
    if len(data) > MAX_PDF_BYTES:
        raise InvalidPDF("The PDF exceeds the upload size limit.")
    deadline = monotonic() + timeout
    if cancelled and cancelled():
        raise WorkerCancelled("PDF processing was cancelled.")
    if not PDF_SLOTS.acquire(timeout=min(timeout, 1.0)):
        raise WorkerFailure("PDF processing is busy. Please try again.")
    try:
        # File-backed input avoids losing pending pipe writes after a polling timeout.
        with TemporaryFile() as source, TemporaryFile() as output:
            source.write(data)
            source.seek(0)
            with subprocess.Popen(
                [sys.executable, "-m", "navigator.pdf_worker", *command],
                cwd=PROJECT_ROOT,
                env={"PATH": "/usr/bin:/bin", "OMP_THREAD_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                stdin=source, stdout=output, stderr=subprocess.DEVNULL,
            ) as process:
                try:
                    while True:
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise WorkerFailure("PDF processing exceeded the time limit.")
                        if cancelled and cancelled():
                            raise WorkerCancelled("PDF processing was cancelled.")
                        try:
                            process.wait(timeout=min(remaining, 0.2))
                            break
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if process.poll() is None:
                        process.kill()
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


@lru_cache(maxsize=1)
def check_worker_confinement() -> None:
    if _run(b"", ["probe"], timeout=5.0) != b"confined":
        raise WorkerFailure("PDF worker confinement could not be verified.")


def render_in_worker(data: bytes, page: int, bbox: BBox) -> bytes:
    result = _run(data, ["render", str(page), *map(str, bbox)])
    if not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise WorkerFailure("The PDF worker did not render an image.")
    return result
