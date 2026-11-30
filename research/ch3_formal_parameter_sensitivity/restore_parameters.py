"""Restore one delivered safety certificate with its exact schedule and thermal trajectory."""
import argparse
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ch3_formal_energy_evaluation"))
import formal_data as data

data.OUT=HERE/"results"
data.TABLES=data.OUT/"tables"
from restore_formal import restore

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("configuration")
    parser.add_argument("repetition",type=int)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    restore(args.case,args.configuration,args.repetition,args.destination)
