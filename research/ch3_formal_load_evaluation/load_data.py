"""Release locations, frozen registration and CSV interfaces for the load study."""
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PRIOR=HERE.parent/"ch3_formal_ambient_evaluation"
sys.path.insert(0,str(PRIOR))
from ambient_data import (ARMS,BASE_TABLES,CASES,OLD,PARTS,PEAKS,PREVIOUS,TIMES,
                          fieldnames,json_out,previous,read_csv,read_json,save_table,sha)

OUT=HERE/"results"
TABLES=OUT/"tables"
LEVELS=(80,100,120)


def data(name):
    return read_csv(TABLES/(name+".csv"))


def write(name,rows,fallback):
    save_table(TABLES/(name+".csv"),rows,fallback)


def registration():
    cases=read_json(HERE/"inputs/cases.json")["cases"]
    by_key={(int(r["load_pct"]),r["id"]):r for r in cases}
    assert len(cases)==len(by_key)==36
    for p in LEVELS:
        for base in CASES:
            r=by_key[p,base["id"]]
            assert r["requests"]*100==base["requests"]*p and r["ambient"]==35 and r["word"]==base["word"]
            assert r["windows"]==base["windows"] and r["horizon_ticks"]==base["horizon_ticks"]
            assert sha(HERE/"inputs/inputs"/r["input"])==r["input_sha256"]
            if p==100:
                assert base["input_sha256"]==r["input_sha256"]
    return by_key


def eligible100():
    d=read_json(HERE/"config/reuse100_decision.json")
    assert type(d["eligible"]) is bool and d["source_commit"]==OLD
    return d["eligible"]


def metric_fields(row,requests):
    if "J" in row:
        row["mJ_per_request"]=1000*float(row["J"])/requests if row["J"]!="" else None
    for src,dst in (("J_proposed","proposed_mJ_per_request"),("J_baseline","baseline_mJ_per_request"),
                    ("representative_difference_J","representative_difference_mJ_per_request"),
                    ("flow_median_difference_J","flow_median_difference_mJ_per_request")):
        if src in row:
            row[dst]=1000*float(row[src])/requests if row[src]!="" else None
    for part in PARTS:
        if part in row:
            row[part.removesuffix("_J")+"_mJ_per_request"]=1000*float(row[part])/requests if row[part]!="" else None
    return row

