"""Write or verify SHA-256 checksums for all published evidence, figures and reports."""
import argparse
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "SHA256SUMS"

def checksums():
    records = []
    for path in sorted(HERE.rglob("*"), key=lambda p:p.relative_to(HERE).as_posix()):
        if (not path.is_file() or path == MANIFEST or "__pycache__" in path.parts or
                path.suffix in {".pyc",".pdf"}):
            continue
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        records.append(digest + "  " + path.relative_to(HERE).as_posix() + "\n")
    return "".join(records).encode("utf8")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write",action="store_true")
    args = p.parse_args()
    data = checksums()
    if args.write:
        MANIFEST.write_bytes(data)
    elif data != MANIFEST.read_bytes():
        raise ValueError("Files differ from the published checksums")
    print(f"{len(data.splitlines())} files, SHA-256 of manifest {hashlib.sha256(data).hexdigest()}")

if __name__ == "__main__":
    main()
