"""Independent check of registration, hash order, raw clocks, workload strata, and historical traffic."""
import csv,gzip,hashlib,itertools,json,sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
HERE=Path(__file__).resolve().parent
REG=HERE/"registration"
def sha(b):return hashlib.sha256(b).hexdigest()
def rows(name):
    with (REG/name).open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))
def verify():
    items=json.loads((REG/"cases.json").read_bytes())["cases"]
    oldwords={r["word"] for r in rows("exclusion_words.csv")}
    old=rows("historical_request_files.csv");blocked={r[k] for r in old for k in ("csv_sha256","traffic_sha256","release_sorted_sha256")}
    decisions=rows("selection.csv");assert len(items)==12
    assert {(x["windows"],x["group"]) for x in items}==set(itertools.product((8,10,12,16),("light","balanced","heavy")))
    for idx,x in enumerate(items,1):
        n=x["windows"];w=x["word"];name=x["id"]
        h={"light":(n+1)//3,"balanced":n//2,"heavy":n-(n+1)//3}[x["group"]]
        assert w.count("H")==x["heavy"]==h and len(w)==n and x["light"]==n-h
        assert name==f"N{idx:02d}"
        allwords=sorted((sha(("ch4-independent-final/v1/"+s).encode()),s) for c in itertools.product("HL",repeat=n) if c.count("H")==h for s in ["".join(c)])
        picks=[r for r in decisions if r["case"]==name]
        for j,r in enumerate(picks):
            assert allwords[j]==(r["sort_hash"],r["word"]) and int(r["rank"])==j+1
            if j+1<len(picks):
                assert r["word"] in oldwords or r["csv_sha256"] in blocked or r["traffic_sha256"] in blocked
        assert picks[-1]["decision"]=="selected" and picks[-1]["word"]==w and w not in oldwords
        p=REG/"inputs"/x["input"];data=list(csv.DictReader(p.read_text(encoding="utf8").splitlines()))
        # Independent construction from the period and half-period phase, retaining exact rationals.
        expected=[]
        for scene,ch in enumerate(w):
            for kind,rate in (("A",20),("B",10 if ch=="L" else 30)):
                for stream in (1,2):
                    for tick in range(rate):
                        release=scene*1000+Fraction(1000*(2*tick+stream-1),2*rate)
                        expected.append((release,kind+str(stream),kind,scene))
        expected.sort()
        canonical=[]
        for i,(r,(release,stream,kind,scene)) in enumerate(zip(data,expected,strict=True)):
            assert int(r["request"])==i and (r["stream"],r["kind"],int(r["scene"]))==(stream,kind,scene)
            assert Fraction(r["release_ms"])==release and Fraction(r["deadline_ms"])==release+300
            assert int(r["release_tick"])==-(-10*release//1) and int(r["deadline_tick"])==10*(release+300)//1
            canonical.append([r[k] for k in ("stream","kind","release_tick","deadline_tick")])
        assert len(data)==x["requests"] and x["over_1280"]==(len(data)>1280)
        rawsha=sha(p.read_bytes());traffic=sha(json.dumps(canonical,separators=(",",":")).encode())
        assert rawsha==x["input_sha256"] and traffic==x["traffic_sha256"] and not {rawsha,traffic}&blocked
        blocked.update((rawsha,traffic));oldwords.add(w)
    print("checked all independent request clocks, strata, exclusions and hash ranks")
if __name__=="__main__":verify()
