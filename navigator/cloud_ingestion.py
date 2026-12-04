"""Explicitly invoked staging worker path for published private PDF evidence."""

import hashlib
import json
import subprocess
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID

from navigator.cloud_pdf_storage import MAX_PDF_BYTES
from navigator.private_pdf_delivery import DeliveryUnavailable, PdfPrincipal

PROJECT = Path(__file__).resolve().parents[1]
MAX_MANIFEST = 1024 * 1024
MAX_PREVIEW = 2 * 1024 * 1024


class ConfinedExtractionFailed(RuntimeError):
    pass


def _run_confined(source, interpreter, arguments, limit, max_pdf_bytes):
    if not isinstance(source, bytes) or len(source) > max_pdf_bytes or not source.startswith(b"%PDF-"):
        raise ConfinedExtractionFailed("The staged PDF exceeds the worker bounds.")
    if not isinstance(interpreter, Path) or not interpreter.is_absolute():
        raise ConfinedExtractionFailed("Configure an absolute path to the reviewed PDFium interpreter.")
    with TemporaryFile() as output:
        try:
            subprocess.run(
                [str(interpreter), "-m", "evaluation.pdfium_probe", *arguments],
                input=source, stdout=output, stderr=subprocess.DEVNULL,
                cwd=PROJECT, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
                                  "RPN_PDFIUM_INPUT_BYTES": str(max_pdf_bytes)},
                check=True, timeout=10,
            )
            output.seek(0)
            data = output.read(limit + 1)
            if len(data) > limit:
                raise ConfinedExtractionFailed("The confined worker output exceeds its limit.")
        except (OSError, subprocess.SubprocessError, ValueError):
            raise ConfinedExtractionFailed("The confined native PDF worker did not return evidence.") from None
    return data


def confined_manifest(source, interpreter, *, max_pdf_bytes=MAX_PDF_BYTES):
    try:
        manifest = json.loads(_run_confined(source, interpreter, ("manifest",), MAX_MANIFEST, max_pdf_bytes))
    except ValueError:
        raise ConfinedExtractionFailed("The worker returned invalid evidence.") from None
    if not isinstance(manifest, dict) or manifest.get("sha256") != hashlib.sha256(source).hexdigest():
        raise ConfinedExtractionFailed("The worker manifest does not match the staged PDF.")
    return manifest


def render_stored_citation(source, citation, *, interpreter, parser_lock=None, max_pdf_bytes=MAX_PDF_BYTES):
    if hashlib.sha256(source).hexdigest() != citation.paper_id:
        return None
    return render_document_page(source, citation.page, interpreter=interpreter, parser_lock=parser_lock,
                                max_pdf_bytes=max_pdf_bytes, box=citation.bbox)


def render_document_page(source, page, *, interpreter, parser_lock=None, max_pdf_bytes=MAX_PDF_BYTES, box=None):
    arguments = (("page-preview", str(page)) if box is None
                 else ("citation-preview", str(page), *map(str, box)))
    with parser_lock if parser_lock is not None else nullcontext():
        png = _run_confined(source, interpreter, arguments, MAX_PREVIEW, max_pdf_bytes)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ConfinedExtractionFailed("The worker returned an invalid preview.")
    return png


def publish_staged_pdf(repository, principal, workspace, document, *, interpreter):
    """Read the current source, run confinement, and publish through the scoped transaction."""
    source = repository.read(principal, workspace, document)
    if source is None:
        return None
    manifest = confined_manifest(source, interpreter)
    return repository.publish_evidence(principal, workspace, document, manifest)


def process_ingestion_job(repository, *, interpreter, approved_hashes=None, parser_lock=None,
                          max_pdf_bytes=MAX_PDF_BYTES):
    """Run one leased job. A dead worker leaves its lease available for a later invocation."""
    job = repository.claim_ingestion()
    if job is None:
        return False
    try:
        document, workspace, lease = (UUID(job[key]) for key in ("document", "workspace", "lease"))
        principal = PdfPrincipal(UUID(job["actor"]), UUID(job["session"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise DeliveryUnavailable() from None
    manifest = None
    try:
        source = repository.read(principal, workspace, document)
        if source is not None and (approved_hashes is None or hashlib.sha256(source).hexdigest() in approved_hashes):
            with parser_lock if parser_lock is not None else nullcontext():
                manifest = confined_manifest(source, interpreter, max_pdf_bytes=max_pdf_bytes)
        repository.finish_ingestion(document, lease, manifest)
    except ConfinedExtractionFailed:
        repository.finish_ingestion(document, lease, None)
    return True
