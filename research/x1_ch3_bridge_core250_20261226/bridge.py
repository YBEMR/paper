"""Load extra calendars only; execute the original paired candidate unchanged."""
from pathlib import Path
import sys,runpy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import d,v,cases
d.cases.update(cases)
runpy.run_path(str(v.PR/'candidate.py'),run_name='__main__')

