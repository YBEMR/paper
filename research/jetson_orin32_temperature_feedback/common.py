"""Frozen input adapters for the feedback experiment."""

import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
OUT=HERE/"results"
REG=json.loads((HERE/"REGISTRATION.json").read_text(encoding="utf8"))
ROOT=HERE.parent
CROSS=ROOT/"jetson_task_thermal_cross_validation"
sys.path.insert(0,str(CROSS))
from cross_validation import (CASES, LIMITS, NODES, Action, Replay, csv_rows, decode, model_data,
                              phase_book, read, recipe_text, save, write)
