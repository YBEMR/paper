"""Vary absolute deadlines on frozen releases, preserving exact rational milliseconds."""
import csv
import hashlib
import io
import json
import math
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = HERE.parent / "ch4_independent_final/registration"
NEUTRAL = HERE.parent / "ch3_formal_ambient_evaluation/config/ambient_physics_fixture/inputs/neutral.csv"
INPUT = HERE / "inputs"
LEVELS = (200, 300, 400)
COUNTS = (600, 640, 680, 720, 800, 880, 880, 960, 1040, 1160, 1280, 1400)
FIELDS = ("request", "stream", "scene", "kind", "release_ms", "deadline_ms", "release_tick", "deadline_tick")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(rows, fields):
    fp = io.StringIO(newline="")
    writer = csv.DictWriter(fp, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: row[k] for k in fields} for row in rows)
    return fp.getvalue().encode("utf8")


def write_cases(path, rows):
    path.write_bytes((json.dumps({"cases": rows}, indent=2, ensure_ascii=False) + "\n").encode("utf8"))


def register(base, source, deadline, tail, historical=False):
    raw = source.read_bytes()
    assert digest(raw) == base["input_sha256"]
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf8"))))
    assert len(rows) == base["requests"] and tuple(rows[0]) == FIELDS
    for index, r in enumerate(rows):
        release = Fraction(r["release_ms"])
        assert int(r["request"]) == index and int(r["scene"]) == release // 1000
        assert int(r["release_tick"]) == math.ceil(10 * release)
        assert Fraction(r["deadline_ms"]) == release + 300
        assert int(r["deadline_tick"]) == math.floor(10 * (release + 300))
        absolute = release + deadline
        r["deadline_ms"] = str(absolute)
        r["deadline_tick"] = math.floor(absolute * 10)
        assert r["deadline_tick"] - int(r["release_tick"]) in (deadline * 10 - 1, deadline * 10)
    new = encode(rows, FIELDS)
    if deadline == 300:
        assert new == raw
    pairs = [[r[k] if k != "deadline_tick" else str(r[k]) for k in
              ("stream", "kind", "release_tick", "deadline_tick")] for r in rows]
    traffic = digest(json.dumps(pairs, separators=(",", ":")).encode())
    if deadline == 300 and "traffic_sha256" in base:
        assert traffic == base["traffic_sha256"]
    case = base["case"] if historical else f"{base['case']}_D{deadline}"
    horizon = 10000 * base["windows"] + 10 * tail
    assert max(r["deadline_tick"] for r in rows) < horizon
    dest = INPUT / "inputs" / (case + ".csv")
    dest.write_bytes(new)
    return dict(base, case=case, deadline_ms=deadline, tail_ms=tail, horizon_ticks=horizon,
                input=dest.name, source_path=source.relative_to(HERE.parents[1]).as_posix(),
                base_sha256=digest(raw), input_sha256=digest(new), traffic_sha256=traffic)


def main():
    (INPUT / "inputs").mkdir(parents=True, exist_ok=True)
    bases = json.loads((REG / "cases.json").read_bytes())["cases"]
    assert tuple(b["requests"] for b in bases) == COUNTS
    cases = [register(b, REG / "inputs" / b["input"], dl, 401) for b in bases for dl in LEVELS]
    assert len({r["input_sha256"] for r in cases}) == len(cases) == 36
    neutral = dict(id="NEUTRAL", case="NEUTRAL_LL_T35", index=-1, group="neutral", word="LL",
                   ambient=35, windows=2, requests=120, light=2, heavy=0, over_1280=False,
                   input_sha256="a4f6cf28d513862dc641b9f927d396b5f36af34b02186a23c890b382a6fbfa93")
    write_cases(INPUT / "cases.json", cases)
    write_cases(INPUT / "neutral.json", [register(neutral, NEUTRAL, dl, 401) for dl in LEVELS])
    write_cases(INPUT / "historical_neutral.json", [register(neutral, NEUTRAL, 300, 301, True)])
    fields = ("id","case","word","deadline_ms","tail_ms","requests","horizon_ticks",
              "input","input_sha256","base_sha256","traffic_sha256")
    (INPUT / "requests.csv").write_bytes(encode(cases, fields))
    print("36 formal registrations; 12 original 300 ms byte matches; 3 neutral + 1 historical fixture.")


if __name__ == "__main__":
    main()
