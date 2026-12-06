"""Compatibility entry for the Chapter 3 formal solver."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from final_algorithm.algorithm import OFFICIAL_RULE as SELECTED, main, records, solve


if __name__ == "__main__":
    main()
