import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from navigator.cloud_ingestion import ConfinedExtractionFailed, confined_manifest, publish_staged_pdf

PDF = b"%PDF-1.4\nTest fixture"


def test_worker_binds_manifest_to_source_and_drops_environment(monkeypatch):
    digest = hashlib.sha256(PDF).hexdigest()
    calls = []

    def process(args, *, input, stdout, env, timeout, **options):
        assert args[1:] == ["-m", "evaluation.pdfium_probe", "manifest"]
        assert input == PDF and timeout == 10
        assert set(env) == {"PATH", "PYTHONDONTWRITEBYTECODE"}
        stdout.write(json.dumps({"sha256": digest, "pages": [], "passages": []}).encode())

    monkeypatch.setattr("navigator.cloud_ingestion.subprocess.run", process)
    repository = SimpleNamespace(read=lambda *args: PDF, publish_evidence=lambda *args: calls.append(args) or digest)
    assert publish_staged_pdf(repository, "actor", "workspace", "document", interpreter=Path("/fixture/python")) == digest
    assert calls == [("actor", "workspace", "document", {"sha256": digest, "pages": [], "passages": []})]


def test_worker_rejects_evidence_bound_to_other_bytes(monkeypatch):
    def process(*args, stdout, **options):
        stdout.write(b'{"sha256":"different"}')

    monkeypatch.setattr("navigator.cloud_ingestion.subprocess.run", process)
    with pytest.raises(ConfinedExtractionFailed, match="does not match"):
        confined_manifest(PDF, Path("/fixture/python"))
