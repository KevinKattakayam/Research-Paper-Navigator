"""Create a deterministic file manifest for an already scanned source package."""

import argparse
import hashlib
import json
from pathlib import Path


def manifest(root):
    records = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Source packages must contain regular files and directories.")
        if path.is_file():
            with path.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            records.append({"path": path.relative_to(root).as_posix(),
                            "bytes": path.stat().st_size, "sha256": digest})
    return {"algorithm": "sha256", "files": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    root = parser.parse_args().source
    if root.is_symlink() or not (root / "navigator" / "api.py").is_file():
        parser.error("Select an extracted V2 source package.")
    print(json.dumps(manifest(root), indent=2))


if __name__ == "__main__":
    main()
