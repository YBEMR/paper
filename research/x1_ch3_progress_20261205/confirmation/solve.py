"""Compatibility command for the frozen Chapter 3 profile."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from final_algorithm.algorithm import main, solve


if __name__ == "__main__":
    main()
