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
        assert set(env) == {"PATH", "PYTHONDONTWRITEBYTECODE", "RPN_PDFIUM_INPUT_BYTES"}
        assert env["RPN_PDFIUM_INPUT_BYTES"] == str(2 * 1024 * 1024)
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


def test_worker_processes_one_lease_and_reports_parse_failure_without_evidence(monkeypatch):
    from uuid import UUID
    from navigator.cloud_ingestion import process_ingestion_job

    ids = {name: UUID(int=number) for number, name in enumerate(
        ("document", "workspace", "actor", "session", "lease"), 1)}
    calls = []
    repository = SimpleNamespace(
        claim_ingestion=lambda: {name: str(value) for name, value in ids.items()},
        read=lambda *args: PDF,
        finish_ingestion=lambda *args: calls.append(args),
    )

    def reject(*args, **kwargs):
        raise ConfinedExtractionFailed("bad PDF")

    monkeypatch.setattr("navigator.cloud_ingestion.confined_manifest", reject)
    assert process_ingestion_job(repository, interpreter=Path("/fixture/python"))
    assert calls == [(ids["document"], ids["lease"], None)]
