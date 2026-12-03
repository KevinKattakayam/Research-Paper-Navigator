"""Start the fixture-only authenticated app on a disposable Render service."""

import os
import sys
from hashlib import sha256
from pathlib import Path

import uvicorn

from evaluation.synthetic_pdf import synthetic_pdf
from navigator.cloud_ingestion import confined_manifest
from navigator.cloud_web import staging_app


def main():
    interpreter = Path(sys.executable)
    fixture = synthetic_pdf()
    manifest = confined_manifest(fixture, interpreter)
    quotes = [passage["quote"] for passage in manifest.get("passages", [])]
    if len(manifest.get("pages", [])) != 1 or quotes != ["RPN staging fixture"]:
        raise RuntimeError("The startup confinement fixture did not yield the expected evidence.")
    os.environ.update(
        RPN_STAGING_APPROVED_PDF_SHA256=sha256(fixture).hexdigest(),
        RPN_STAGING_PDFIUM_INTERPRETER=str(interpreter),
        RPN_CLOUD_INGESTION_STATUS_ENABLED="1",
        RPN_CLOUD_LEXICAL_ENABLED="1",
        RPN_CLOUD_GEMINI_FREE_CONFIRMED="0",
        RPN_CLOUD_DISCOVERY_ENABLED="0",
    )
    uvicorn.run(staging_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                proxy_headers=False, access_log=False, timeout_keep_alive=5, timeout_graceful_shutdown=20,
                limit_concurrency=16)


if __name__ == "__main__":
    main()
