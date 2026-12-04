"""Exercise kernel restrictions in disposable workers, without executing OCR."""

import os
import hashlib
import subprocess
import sys

import pymupdf
import pytest

from evaluation.run import fixture_pdf
from navigator.pdf import InvalidPDF, MAX_PAGES
from navigator.pdf_process import extract_in_worker, render_in_worker


def test_worker_kernel_restrictions(tmp_path):
    private = tmp_path / "private"
    private.write_text("fixture only")
    probe = """
import pathlib, socket, sys
from navigator.pdf_confinement import confine
path = pathlib.Path(sys.argv[1])
confine()
checks = [path.read_bytes, lambda: path.write_bytes(b'x'),
          lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM),
          lambda: socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)]
for check in checks:
    try:
        check()
    except PermissionError:
        continue
    raise AssertionError("A PDF worker restriction failed")
"""
    subprocess.run([sys.executable, "-c", probe, str(private)], check=True, timeout=10,
                   env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"})
    assert private.read_text() == "fixture only"


def test_worker_rejects_excess_pages_before_extracting_and_keeps_serving():
    with pymupdf.open() as document:
        for _ in range(MAX_PAGES + 1):
            document.new_page()
        oversized = document.tobytes(no_new_id=True)
    with pytest.raises(InvalidPDF, match="250 pages"):
        extract_in_worker(oversized)
    data = fixture_pdf("Native PDF recovery evidence.")
    passage = extract_in_worker(data).passages[0]
    assert passage.quote == "Native PDF recovery evidence."
    assert render_in_worker(data, passage.page, passage.bbox).startswith(b"\x89PNG\r\n\x1a\n")


def test_child_reads_input_larger_than_pipe_capacity():
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "Native evidence in a larger PDF.")
        document.embfile_add("unused.bin", hashlib.shake_256(b"offline fixture").digest(256 * 1024))
        data = document.tobytes(no_new_id=True)
    assert len(data) > 256 * 1024
    assert extract_in_worker(data).passages[0].quote == "Native evidence in a larger PDF."
