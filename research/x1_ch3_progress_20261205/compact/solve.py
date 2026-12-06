"""Compact Chapter 3 solver. CLI input/output matches final_algorithm/algorithm.py."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from final_algorithm import algorithm

SELECTED="MixedPrefix"


def solve(case):
    """Isolate the electrical profile and return a certified schedule or diagnosis."""
    return algorithm.solve(case,map_rule=SELECTED)


def records(cases):
    """Batch interface for inputs with a common electrical profile and temperature limit."""
    yield from algorithm.records(cases,map_rule=SELECTED)


if __name__=="__main__":
    algorithm.main(default_rule=SELECTED)
