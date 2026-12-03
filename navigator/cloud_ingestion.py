"""Explicitly invoked staging worker path for published private PDF evidence."""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryFile

from navigator.cloud_pdf_storage import MAX_PDF_BYTES

PROJECT = Path(__file__).resolve().parents[1]
MAX_MANIFEST = 1024 * 1024


class ConfinedExtractionFailed(RuntimeError):
    pass


def confined_manifest(source, interpreter):
    if not isinstance(source, bytes) or len(source) > MAX_PDF_BYTES or not source.startswith(b"%PDF-"):
        raise ConfinedExtractionFailed("The staged PDF exceeds the worker bounds.")
    if not isinstance(interpreter, Path) or not interpreter.is_absolute():
        raise ConfinedExtractionFailed("Configure an absolute path to the reviewed PDFium interpreter.")
    with TemporaryFile() as output:
        try:
            subprocess.run(
                [str(interpreter), "-m", "evaluation.pdfium_probe", "manifest"],
                input=source, stdout=output, stderr=subprocess.DEVNULL,
                cwd=PROJECT, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"},
                check=True, timeout=10,
            )
            output.seek(0)
            data = output.read(MAX_MANIFEST + 1)
            if len(data) > MAX_MANIFEST:
                raise ConfinedExtractionFailed("The confined worker output exceeds its limit.")
            manifest = json.loads(data)
        except (OSError, subprocess.SubprocessError, ValueError):
            raise ConfinedExtractionFailed("The confined native PDF worker did not return evidence.") from None
    if not isinstance(manifest, dict) or manifest.get("sha256") != hashlib.sha256(source).hexdigest():
        raise ConfinedExtractionFailed("The worker manifest does not match the staged PDF.")
    return manifest


def publish_staged_pdf(repository, principal, workspace, document, *, interpreter):
    """Read the current source, run confinement, and publish through the scoped transaction."""
    source = repository.read(principal, workspace, document)
    if source is None:
        return None
    manifest = confined_manifest(source, interpreter)
    return repository.publish_evidence(principal, workspace, document, manifest)
