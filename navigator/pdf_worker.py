"""Resource-limited child process for native PDF operations."""

import json
import os
import resource
import sys

MAX_WORKER_OUTPUT = 16 * 1024 * 1024
WORKER_MEMORY = 320 * 1024 * 1024
WORKER_CPU_SECONDS = 20


def main() -> None:
    # Apply operating-system limits before importing the native PDF engine.
    resource.setrlimit(resource.RLIMIT_AS, (WORKER_MEMORY, WORKER_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (WORKER_CPU_SECONDS, WORKER_CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_WORKER_OUTPUT, MAX_WORKER_OUTPUT))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    # Keep diagnostic output from native libraries out of the response protocol.
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as result:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        run(result)


def run(result) -> None:
    from pathlib import Path

    from pydantic import TypeAdapter

    from navigator.pdf import MAX_PDF_BYTES, InvalidPDF, OCRConfig, Paper, parse_pdf, render_passage

    from navigator.pdf_confinement import confine

    operation, *args = sys.argv[1:]
    if operation not in {"extract", "render", "probe"}:
        raise SystemExit(2)
    paper_type = TypeAdapter(Paper) if operation == "extract" else None
    confine(args[1] if operation == "extract" and args else None)
    if operation == "probe":
        result.write(b"confined")
        return
    data = sys.stdin.buffer.read(MAX_PDF_BYTES + 1)
    if operation == "extract":
        ocr = OCRConfig(args[0], Path(args[1])) if args else None
        try:
            paper = parse_pdf(data, ocr, structured=True)
        except InvalidPDF as exc:
            result.write(json.dumps({"error": str(exc)}).encode())
            return
        result.write(paper_type.dump_json(paper))
    else:
        result.write(render_passage(data, int(args[0]), tuple(map(float, args[1:]))))


if __name__ == "__main__":
    main()
