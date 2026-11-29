"""Read the official tables and reconstruct representative schedules without a solver."""
import csv
import hashlib
import json
import sys
import tarfile
import zlib
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/"ch3_formal_energy_evaluation"
sys.path.insert(0,str(OLD))
from formal_data import ARMS, CASES, PARTS, PEAKS
from plot_physical import load_model

OUT=HERE/"results"
LEVELS=(80,100,120)
CASES_BY_ID={o["id"]:o for o in CASES}
FLOWS=tuple(CASES_BY_ID)
TYPICAL=("N02","N09","N12")
GROUPS=(("main",ARMS[:5]),("aux",("Proposed",*ARMS[5:])))
DOMAINS=("cpu","gpu","npu")


def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass
class Physical:
    trace:np.ndarray
    units:list
    switches:list
    clocks:dict
    rep:int
    plan:str


class Data:
    def __init__(self,tmp):
        self.sources=set()
        self.frozen={}
        self.reg={(q["load_pct"],q["id"]):q for q in self.json(HERE/"inputs/cases.json")["cases"]}
        assert len(self.reg)==36
        self.reuse=self.json(HERE/"config/reuse100_decision.json")["eligible"]
        for q in self.reg.values():
            path=HERE/"inputs/inputs"/q["input"]
            assert sha_file(path)==q["input_sha256"]
            self.sources.add(path)
        self.tables={}
        for name in ("cells","flow_results","representatives","methods","flow_pairs","steps","failed_candidates",
                     "fixed_load_energy","load_comparisons","fixed_pair_savings","pair_subset_savings","census","frequency_residency"):
            path=OUT/"tables"/(name+".csv")
            self.sources.add(path)
            with path.open(encoding="utf-8-sig",newline="") as f:self.tables[name]=list(csv.DictReader(f))
        self.flow=self.index("flow_results")
        self.rep=self.index("representatives")
        self.pair=self.index("flow_pairs","other")
        self.cell={(int(r["load_pct"]),r["case"],r["arm"],int(r["rep"])):r for r in self.tables["cells"]}
        self.census={(int(r["load_pct"]),r["case"],r["arm"],int(r["rep"])):r["state"] for r in self.tables["census"]}
        self.runs=defaultdict(list)
        for r in self.tables["steps"]:
            key=int(r["load_pct"]),r["case"],r["arm"],int(r["rep"])
            self.runs[key].append((float(r["t"]),float(r["J"])))
        assert len(self.flow)==len(self.rep)==252 and len(self.census)==756
        for key,r in self.cell.items():
            points=self.runs.get(key,[])
            assert bool(points)==(r["safe"]=="1")
            assert all(0<=t<=60 for t,j in points)
            assert all(t1<=t2 and j2<j1 for (t1,j1),(t2,j2) in zip(points,points[1:]))
            if points:assert abs(points[-1][1]-float(r["J"]))<1e-8
        for (level,case,arm),r in self.flow.items():
            n=self.reg[level,case]["requests"]
            assert int(r["requests"])==n and bool(r["mJ_per_request"])==bool(r["J"])
            if r["J"]:assert np.isclose(float(r["mJ_per_request"]),1000*float(r["J"])/n)
        self.fixed={(r["arm"],int(r["load_pct"])):r for r in self.tables["fixed_load_energy"]}
        self.load_pair={(r["arm"],int(r["low_pct"]),int(r["high_pct"])):r for r in self.tables["load_comparisons"]}
        self.fixed_pairs={(r["other"],int(r["load_pct"])):r for r in self.tables["fixed_pair_savings"]}
        self.double={(r["other"],int(r["low_pct"]),int(r["high_pct"]),int(r["load_pct"])):r
                     for r in self.tables["pair_subset_savings"]}
        self.model=load_model(tmp/"p1")
        source_audit=self.json(OLD/"config/source_audit.json")
        self.frozen["source_commit"]=source_audit["refs"]["efficiency"]
        self.frozen["model_files"]={p.relative_to(tmp/"p1").as_posix():sha_file(p) for p in sorted((tmp/"p1").rglob("*"))
                                  if p.is_file() and p.suffix in (".py",".csv",".json")}
        self.ghz={}
        for profile in ("cpu_npu_profiles","gpu_profiles"):
            with (tmp/"p1/config"/(profile+".csv")).open(encoding="utf8",newline="") as f:
                for r in csv.DictReader(f):
                    dom=r.get("domain","gpu")
                    self.ghz[dom,int(r["k"])]=float(Fraction(r["MHz"])/1000 if dom=="gpu" else Fraction(r["GHz"]))
        self.freq_rows=defaultdict(list)
        for r in self.tables["frequency_residency"]:
            self.freq_rows[int(r["load_pct"]),r["case"],r["arm"],int(r["rep"])].append(r)
        self.physical={}
        self.rebuilt={}

    def json(self,path):
        self.sources.add(path)
        return json.loads(path.read_bytes())

    def index(self,name,arm="arm"):
        return {(int(r["load_pct"]),r["case"],r[arm]):r for r in self.tables[name]}

    def unpack(self,level,case,r):
        folder=(OLD/"results/physical"/case) if level==100 else OUT/"physical"/f"L{level}"/case
        db=self.json(folder/"index.json")
        plan=r["plan"];record=db["plans"][plan]
        bytar=defaultdict(set)
        bytar[record["archive"]].add(plan+"/plan")
        arch,cert_name=db["certificates"][r["certificate_sha256"]]
        bytar[arch].add(cert_name)
        for block in record["blocks"]:bytar[db["blocks"][block]].add("blocks/"+block)
        payload={}
        for arch,members in bytar.items():
            path=folder/arch;self.sources.add(path)
            with tarfile.open(path,"r|") as tf:
                for info in tf:
                    if info.name in members:payload[info.name]=zlib.decompress(tf.extractfile(info).read())
        cert=payload[cert_name];raw_plan=payload[plan+"/plan"]
        assert sha(cert)==r["certificate_sha256"] and sha(raw_plan)==record["plan_sha"]
        assert sha(raw_plan.strip())==plan
        raw=b"".join(payload["blocks/"+b] for b in record["blocks"])
        assert sha(raw)==record["trace_sha"]==r["trace_sha256"]
        return json.loads(raw_plan),json.loads(cert),np.frombuffer(raw,dtype=np.float64).reshape(record["shape"])

    def schedule(self,level,case,arm):
        key=level,case,arm
        if key in self.physical:return self.physical[key]
        row=self.rep[key]
        if not row["plan"]:return None
        n=int(row["rep"]);q=self.reg[level,case]
        cell=self.cell[level,case,arm,n]
        assert row["plan"]==cell["plan"] and row["certificate_sha256"]==cell["certificate_sha256"]
        plan,cert,trace=self.unpack(level,case,row)
        m=cert["metrics"]
        assert cert["plan_sha256"]==row["plan"] and m["status"]=="SAFE" and plan["case"]==q["case"]
        assert abs(m["E_J"]-float(row["J"]))<1e-8 and abs(sum(m[k] for k in PARTS)-m["E_J"])<1e-8
        for part in PARTS:
            assert np.isclose(m[part],float(row[part]),rtol=0,atol=1e-8)
            per_request=part.removesuffix("_J")+"_mJ_per_request"
            assert np.isclose(float(row[per_request]),1000*m[part]/q["requests"])
        assert np.allclose(m["peak_hi"],[float(row[k]) for k in PEAKS],rtol=0,atol=1e-8)
        assert max(m["peak_hi"])<=80 and np.all(trace[:,18:22]<=np.array(m["peak_hi"])+1e-8)
        assert trace[0,0]==0 and trace[-1,1]==q["horizon_ticks"]
        assert np.array_equal(trace[:-1,1],trace[1:,0]) and np.array_equal(trace[:-1,18:22],trace[1:,14:18])
        model_key=level,case
        if model_key not in self.rebuilt:
            with (HERE/"inputs/inputs"/q["input"]).open(encoding="utf8",newline="") as f:
                req=[dict(r,release_tick=int(r["release_tick"]),deadline_tick=int(r["deadline_tick"])) for r in csv.DictReader(f)]
            assert len(req)==q["requests"] and all(int(r["request"])==i for i,r in enumerate(req))
            original=self.model.requests
            self.model.CFG["instances"][q["case"]]=[list(q["word"]),1,35,1]
            try:
                self.model.requests=lambda name:req if name==q["case"] else original(name)
                self.rebuilt[model_key]=self.model.Problem(q["case"])
            finally:self.model.requests=original
        p=self.rebuilt[model_key]
        assert np.allclose(trace[0,14:18],p.initial,rtol=0,atol=1e-8)
        low={tuple(x) for x in plan["low"]}
        units,sw,_=self.model.transitions(p,plan["rows"],low)
        electrical,sw2,_=self.model.event_arrays(p,plan["rows"],low)
        assert sw==sw2==[tuple(x) for x in cert["switches"]] and np.array_equal(electrical,trace[:,:14])
        assert sum(map(len,units))==3*q["requests"]
        clocks={}
        frequency_rows=self.freq_rows[level,case,arm,n]
        for j,dom in enumerate(DOMAINS):
            times=[0];ks=[0]
            for start,end,domain,old,new in sw:
                if j==domain:
                    assert ks[-1]==old
                    times.append(end);ks.append(new)
            times.append(p.horizon);ks.append(ks[-1])
            freq=np.array([self.ghz[dom,k] for k in ks])
            clocks[dom]=np.array(times)/10000,freq
            rows=[r for r in frequency_rows if r["domain"].lower()==dom]
            assert rows,(key,dom)
            dwell=np.diff(times)/10000
            for r in rows:
                k=int(r["opp_index"])
                assert np.isclose(float(r["frequency_GHz"]),self.ghz[dom,k])
                assert np.isclose(float(r["residency_s"]),sum(dwell[np.array(ks[:-1])==k]),atol=1e-8)
                assert np.isclose(float(r["mean_residency_GHz"]),np.dot(dwell,freq[:-1])/sum(dwell))
                assert int(r["domain_switch_count"])==len(times)-2
                switch_ticks=sum(end-start for start,end,d,old,new in sw if d==j and old==k)
                assert np.isclose(float(r["transition_s"]),switch_ticks/10000)
            assert np.isclose(sum(float(r["residency_s"]) for r in rows),p.horizon/10000)
        self.physical[key]=Physical(trace,units,sw,clocks,n,row["plan"])
        return self.physical[key]
