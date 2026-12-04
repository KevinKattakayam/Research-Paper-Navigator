import hashlib
import json

import pytest

from evaluation.research_retrieval import read_judgments


def test_held_out_judgments_require_the_recorded_checksum(tmp_path):
    manifest = tmp_path / "test.jsonl"
    manifest.write_text(json.dumps({"name": "held-out-scoped-fixture", "question": "Find optics.",
                                    "paper_ids": ["a" * 64], "relevant_ids": ["a" * 64 + ".1.1"]}) + "\n")
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    provenance = tmp_path / "provenance.json"
    provenance.write_text(json.dumps({
        "dataset": "project-authored fixture", "version": "1", "license": "fixture for local verification",
        "terms_url": "https://example.com/fixture", "held_out_split": "test",
        "adjudication": "Author drafted deterministic fixture.",
        "judgments_sha256": digest,
    }))
    rows, measured, metadata = read_judgments(manifest, provenance)
    assert rows[0].name == "held-out-scoped-fixture" and measured == digest
    assert metadata.held_out_split == "test"
    manifest.write_text(manifest.read_text() + "\n")
    with pytest.raises(ValueError, match="changed"):
        read_judgments(manifest, provenance)
