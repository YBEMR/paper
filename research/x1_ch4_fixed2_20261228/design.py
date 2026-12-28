"""Fixed inputs for the two 1850-case replications and a paired hot-load sweep."""
import hashlib, json, os, random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LEAN = Path(os.environ["LEAN_ROOT"]) / "research/x1_ch3_exact_five_20261226"
FAST = Path(os.environ["FAST_ROOT"]) / "research/x1_ch4_lean_holdout_20261227"
PINS = {
    "original": (LEAN, "cab0973ab81b977b5011860040b907109b8f1665f181abdcb3a9a40d48d12bc6"),
    "holdout": (FAST, "250a6d619f708d0307e917e5af36b2d6a4a258f5df90e485657c3595700a12a8"),
}
SEED = 2026122806
RATES = (144, 152, 160)
TEMPS = (39, 39.5, 40, 40.5, 41)
ARMS = ("F4", "Freq2", "C")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def key(c):
    return digest(canon({k:v for k,v in c.items() if k!="id"}).encode())


def project(i, rate):
    # Same least-squares two-class integer allocation as the 128/s design.
    a = max((3*rate+9)//10, min((i*rate+64)//128, 7*rate//10))
    return (a, rate-a)


def build():
    cases = {}
    meta = {}
    used = set()
    for group,(folder,pin) in PINS.items():
        raw = (folder/"manifest.json").read_bytes()
        assert digest(raw) == pin
        m = json.loads(raw)
        used.update((tuple(a),tuple(b)) for c in m["cases"].values()
                    for a,b in zip(c["counts"], c["counts"][1:]))
        tags = {x["tag"] for x in m["thermal"]+m["layout"]}
        assert len(tags)==1850 and not tags.intersection(cases)
        for row in m["layout"]+m["thermal"]:
            tag = row['tag']
            c = m['cases'][tag]
            cases[tag] = c
            meta.setdefault(tag, dict(group=group, pair=row["pair"], panels=[]))["panels"].append(row.get("axis","thermal"))
            assert meta[tag]["pair"]==row["pair"]
        assert len({key(cases[t]) for t in tags})==1850
    base = next(cases[t] for t in sorted(cases) if cases[t]["ambient_C"]==40)
    assert base["deadline_ms"]==35 and base["plant"]=="P0-S-E0" and base["history_period"]==2600
    rng = random.Random(SEED)
    blocks = []
    rejected = 0
    while len(blocks)<50:
        a,b = rng.randrange(39,90),rng.randrange(39,90)
        pairs = {r:(project(a,r),project(b,r)) for r in RATES}
        if a==b or any(x==y or (x,y) in used for x,y in pairs.values()):
            rejected += 1
            continue
        used.update(pairs.values())
        blocks.append([a,b])
        i = len(blocks)
        for r,(x,y) in pairs.items():
            for temp in TEMPS:
                tag = f"B{r}_{int(10*temp):03d}_{i:02d}"
                assert tag not in cases
                cases[tag] = dict(base,id=tag,counts=[list(x),list(y)],ambient_C=temp)
                meta[tag] = dict(group="hot",pair=i,panels=["hot"])
    assert len(cases)==len(set(map(key,cases.values())))==4450
    assert all(c['limit_C']==80 and c['scene_s']==1 for c in cases.values())
    return dict(cases=cases,meta=meta,seed=SEED,blocks128_first_class=blocks,rejected=rejected,
                pins={k:v[1] for k,v in PINS.items()},arms=ARMS,rates=RATES,temps=TEMPS)


def checked():
    expected = (ROOT/"design.sha256").read_text().split()[0]
    m = build()
    assert digest((canon(m)+"\n").encode())==expected
    return m


if __name__=="__main__":
    m = build()
    raw = (canon(m)+"\n").encode()
    for name, data in (("design.sha256",digest(raw)+"  manifest.json\n"),
                       ("hot.json",canon({k:v for k,v in m["cases"].items() if m["meta"][k]["group"]=="hot"})+"\n")):
        path=ROOT/name
        if path.exists():
            assert path.read_bytes()==data.encode()
        else:
            path.write_bytes(data.encode())
    if "MANIFEST_OUT" in os.environ:
        Path(os.environ["MANIFEST_OUT"]).write_bytes(raw)
    print(len(m["cases"]), digest(raw), "rejected", m["rejected"])
