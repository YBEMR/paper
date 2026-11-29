"""Create or verify the deadline release's byte-level SHA-256 manifest."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ch3_formal_energy_evaluation"))
import release_manifest


if __name__ == "__main__":
    release_manifest.HERE = HERE
    release_manifest.MANIFEST = HERE / "SHA256SUMS"
    release_manifest.main()
