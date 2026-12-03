"""Read local Git objects and report only aggregate privacy signals."""

import argparse
import json
import re
import sqlite3
import subprocess
from collections import Counter
from contextlib import closing
from pathlib import Path

LIMIT = 2 * 1024 * 1024
# Narrow shapes reduce matches from code examples and fixture strings.
TOKENS = {
    "cloud_access_key_id": re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "github_token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{65,})\b"),
    "provider_token": re.compile(rb"\b(?:sk-(?:proj-|ant-api[0-9]+-)?[A-Za-z0-9_-]{40,}|AIza[0-9A-Za-z_-]{35})\b"),
    "private_key_header": re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"),
    "network_url_with_userinfo": re.compile(rb"\b(?:https?|postgres(?:ql)?|mysql|mongodb)://[^\s/:]+:[^\s/@]+@"),
}
EMAIL = re.compile(rb"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
MODEL_SUFFIX = {".gguf", ".safetensors", ".onnx", ".pth", ".pt", ".ckpt"}
DB_SUFFIX = {".sqlite", ".sqlite3", ".db"}


def git(*args, data=None):
    return subprocess.run(["git", *args], input=data, check=True, stdout=subprocess.PIPE).stdout


def history():
    objects = {}
    for row in git("rev-list", "--objects", "--all", "--reflog").splitlines():
        oid, _, name = row.partition(b" ")
        objects[oid] = name.decode(errors="replace")
    listed = git("cat-file", "--batch-check", data=b"\n".join(objects) + b"\n")
    counts = Counter()
    types = Counter()
    signals = Counter()
    for line in listed.splitlines():
        oid, kind, size = line.split()
        if kind != b"blob":
            continue
        counts["blobs"] += 1
        path = Path(objects[oid])
        if path.suffix.lower() in MODEL_SUFFIX:
            types["model_file_extension"] += 1
        if path.suffix.lower() in DB_SUFFIX:
            types["database_extension"] += 1
        if path.suffix.lower() == ".pdf":
            types["pdf_extension"] += 1
        if path.suffix.lower() == ".bin":
            types["generic_binary_extension"] += 1
        if int(size) > LIMIT:
            counts["over_2_mib"] += 1
            continue
        content = git("cat-file", "blob", oid.decode())
        if b"\x00" in content:
            counts["binary_excluded_from_text_patterns"] += 1
            continue
        counts["scanned_text_blobs"] += 1
        for label, pattern in TOKENS.items():
            if pattern.search(content):
                signals[label] += 1
        if EMAIL.search(content):
            signals["email_shape"] += 1
    addresses = {value for value in git("log", "--all", "--format=%ae%n%ce").splitlines() if EMAIL.fullmatch(value)}
    return {"objects": dict(counts), "artifact_paths_by_unique_blob": dict(types),
            "text_signals_by_unique_blob": dict(signals), "author_or_committer_email_shapes": len(addresses)}


def legacy_index(root):
    path = root / "chromadb" / "chroma.sqlite3"
    if not path.is_file():
        return {"available": False}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        result = {"available": True, "sqlite_bytes": path.stat().st_size,
                  "stored_collections": db.execute("SELECT count(*) FROM collections").fetchone()[0]
                  if "collections" in tables else None,
                  "stored_embedding_ids": db.execute("SELECT count(*) FROM embeddings").fetchone()[0]
                  if "embeddings" in tables else None}
        if "embedding_metadata" in tables:
            count, largest = db.execute(
                """SELECT count(*),max(length(string_value)) FROM embedding_metadata
                   WHERE key='chroma:document' AND string_value IS NOT NULL""",
            ).fetchone()
            result.update(stored_source_text_rows=count, maximum_source_text_characters=largest,
                          other_metadata_rows=db.execute(
                              "SELECT count(*) FROM embedding_metadata WHERE key<>'chroma:document'",
                          ).fetchone()[0])
            matches = sum(bool(EMAIL.search(value.encode())) for (value,) in db.execute(
                "SELECT string_value FROM embedding_metadata WHERE string_value IS NOT NULL"))
            result["string_metadata_rows_with_email_shape"] = matches
    files = list((root / "chromadb").glob("*/*.bin"))
    result.update(binary_index_files=len(files), binary_index_bytes=sum(file.stat().st_size for file in files))
    return result


def scan_package(root):
    """Aggregate checks for a disposable, history-free V2 source export."""
    findings = Counter()
    signals = Counter()
    scanned = 0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            findings["symbolic_links"] += 1
            continue
        if path.name in {".git", "chromadb", "figures", "__pycache__", ".pytest_cache", ".venv"}:
            findings["private_or_generated_paths"] += 1
        if not path.is_file():
            continue
        if (path.suffix.lower() in DB_SUFFIX | MODEL_SUFFIX | {".pdf", ".bin", ".pyc", ".pem", ".key"}
                or (path.name.startswith(".env") and path.name != ".env.example")):
            findings["unapproved_file_types"] += 1
            continue
        if relative == Path("docs/workspace.png"):
            continue
        if path.stat().st_size > LIMIT:
            findings["large_unreviewed_files"] += 1
            continue
        content = path.read_bytes()
        if b"\x00" in content:
            findings["unreviewed_binary_files"] += 1
            continue
        scanned += 1
        for label, pattern in TOKENS.items():
            if pattern.search(content):
                signals[label] += 1
    return {"scanned_text_files": scanned, "findings": dict(findings), "credential_shapes": dict(signals)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="Check a disposable V2 source archive before installation.")
    args = parser.parse_args()
    if args.export:
        if not args.export.is_dir() or args.export.is_symlink() or not (args.export / "navigator" / "api.py").is_file():
            parser.error("Choose an extracted V2 source package.")
        result = scan_package(args.export)
        print(json.dumps(result, indent=2))
        return int(bool(result["findings"] or result["credential_shapes"]))
    root = Path(git("rev-parse", "--show-toplevel").decode().strip())
    print(json.dumps({"git": history(), "legacy_chroma": legacy_index(root)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
