"""Register periodic request streams and check the original input byte for byte."""
import csv
import hashlib
import io
import json
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = HERE.parent / "ch4_independent_final/registration"
DEST = HERE / "inputs"
LOADS = (80, 100, 120)
EXPECTED = [
    (480,600,720), (512,640,768), (544,680,816), (576,720,864),
    (640,800,960), (704,880,1056), (704,880,1056), (768,960,1152),
    (832,1040,1248), (928,1160,1392), (1024,1280,1536), (1120,1400,1680),
]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build_rows(word, load_pct):
    """Frozen profiles.requests release loop, scaling only its two per-type rates."""
    assert load_pct in LOADS and set(word) <= {"L","H"} and word
    rows = []
    for scene, level in enumerate(word):
        for kind in "AB":
            standard_rate = 20 if kind == "A" else {"L":10, "H":30}[level]
            period = Fraction(1000 * 100, standard_rate * load_pct)
            for stream in (1, 2):
                release = scene * 1000 + (stream - 1) * period / 2
                while release < (scene + 1) * 1000:
                    deadline = release + 300
                    rows.append(dict(stream=kind+str(stream), scene=scene, kind=kind,
                                     release_ms=release, deadline_ms=deadline,
                                     release_tick=math.ceil(10*release), deadline_tick=math.floor(10*deadline)))
                    release += period
    rows.sort(key=lambda row:(row["release_ms"], row["stream"]))
    return [dict(request=i, **row) for i,row in enumerate(rows)]


def csv_bytes(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def dump(p, obj):
    p.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2)+"\n").encode())


def check_rows(rows, word, pct):
    # Independent closed-form substream oracle (paired release index; no while loop).
    counts = Counter()
    for i, r in enumerate(rows):
        window = r["scene"]
        stream = r["stream"]
        level = word[window]
        n = {"A":{80:16,100:20,120:24},
             "BL":{80:8,100:10,120:12}, "BH":{80:24,100:30,120:36}}[
                 "A" if stream[0]=="A" else "B"+level][pct]
        key = (window,stream)
        t = Fraction(window*1000) + Fraction((2*counts[key]+int(stream[1])-1)*500, n)
        assert r["request"] == i and r["kind"] == stream[0] and t == r["release_ms"]
        assert r["deadline_ms"] == t+300 and r["release_tick"] == -(-t.numerator*10//t.denominator)
        assert r["deadline_tick"] == (t+300)*10//1
        counts[key] += 1
    for i,level in enumerate(word):
        a, b = (40*pct//100, (60 if level=="H" else 20)*pct//100)
        assert [counts[i,s] for s in ("A1","A2","B1","B2")]==[a//2,a//2,b//2,b//2]


def register(base, pct, neutral=False):
    case = base["case"] + ("" if pct == 100 else f"_L{pct}")
    rows = build_rows(base["word"],pct)
    check_rows(rows,base["word"],pct)
    raw = csv_bytes(rows)
    if not neutral:
        assert len(rows) == EXPECTED[base["index"]][LOADS.index(pct)]
        if pct == 100:
            assert raw == (REG/"inputs"/base["input"]).read_bytes()
            assert sha(raw) == base["input_sha256"]
    traffic = [(str(x["stream"]),str(x["kind"]),str(x["release_tick"]),str(x["deadline_tick"])) for x in rows]
    digest = sha(json.dumps(traffic,separators=(",",":")).encode())
    if not neutral and pct == 100:
        assert digest == base["traffic_sha256"]
    data = dict(base, case=case, load_pct=pct, input=case+".csv", requests=len(rows),
                input_sha256=sha(raw), traffic_sha256=digest, over_1280=len(rows)>1280)
    assert data["horizon_ticks"] == len(base["word"])*10000+3010
    (DEST/"inputs"/data["input"]).write_bytes(raw)
    return data


def main():
    bases = json.loads((REG/"cases.json").read_bytes())["cases"]
    (DEST/"inputs").mkdir(parents=True,exist_ok=True)
    cases = [register(b,p) for b in bases for p in LOADS]
    neutral = dict(case="NEUTRAL_LL_T35",id="NEUTRAL",index=-1,group="neutral",word="LL",
                   windows=2,ambient=35,horizon_ticks=23010,light=2,heavy=0)
    dump(DEST/"cases.json",dict(cases=cases))
    dump(DEST/"neutral.json",dict(cases=[register(neutral,p,True) for p in LOADS]))
    assert len({x["input_sha256"] for x in cases}) == 36
    fields = ("id","word","load_pct","requests","horizon_ticks","input","input_sha256","traffic_sha256")
    (DEST/"requests.csv").write_bytes(csv_bytes([{k:x[k] for k in fields} for x in cases]))
    print("Validated all 36 formal inputs, 12 byte-identical originals and 3 neutral fixtures.")


if __name__ == "__main__":
    main()
