"""Closed-run evidence, fixed contrasts and physical views for bilingual ablation plots."""
import csv
import hashlib
import json
import sys
import tarfile
import zlib
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median

import numpy as np

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/"ch3_formal_energy_evaluation"
sys.path.insert(0,str(OLD))
from formal_data import CASES,PARTS,PEAKS,REG
from plot_physical import load_model

OUT=HERE/"results"
FLOWS=tuple(o["id"] for o in CASES)
CASE={o["id"]:o for o in CASES}
TYPICAL=("N02","N09","N12")
ARMS=("Full","No-Analytic-Quota","No-Thermal-Risk","Energy-Only-Beam","No-Global-DVFS","No-Thermal-DVFS",
      "Clustered-Assignment","Single-Safe-Map","Safe-Maps-Only")
FULL=ARMS[0]
GROUPS=(("main",ARMS[:6]),("supp",("Full",*ARMS[6:])))
COMPARISONS=(("main",tuple((FULL,a) for a in ARMS[1:6])),
             ("supp",((FULL,ARMS[6]),(ARMS[8],ARMS[7]),(FULL,ARMS[8]),(FULL,ARMS[7]))))
DOMAINS=("cpu","gpu","npu")


def file_hash(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()


def hash_bytes(b):
    return hashlib.sha256(b).hexdigest()


class Data:
    def __init__(self,tmp):
        self.sources=set()
        self._tables={}
        self.reps={(r["case"],r["arm"]):r for r in self.table("representatives")}
        self.cells={(r["case"],r["arm"],int(r["rep"])):r for r in self.table("cells")}
        self.flows={(r["case"],r["arm"]):r for r in self.table("flow_results")}
        self.methods={r["arm"]:r for r in self.table("methods")}
        self.pairs={(r["case"],r["retained"],r["removed"]):r for r in self.table("pairs")}
        self.steps=defaultdict(list)
        for r in self.table("steps"):
            self.steps[r["case"],r["arm"],int(r["rep"])].append((float(r["t"]),float(r["J"])))
        assert len(self.reps)==len(self.flows)==12*9 and set(self.methods)==set(ARMS)
        for key,cell in self.cells.items():
            if cell["safe"] not in ("0","1"):continue
            pts=self.steps.get(key,[])
            assert bool(pts)==(cell["safe"]=="1")
            assert all(0<=t<=60 for t,j in pts) and all(t0<=t1 and j1<j0 for (t0,j0),(t1,j1) in zip(pts,pts[1:]))
            if pts:assert np.isclose(pts[-1][1],float(cell["J"]))
        self.model=load_model(tmp/"p1")
        self.model_ref=self.read_json(OLD/"config/source_audit.json")["refs"]["efficiency"]
        self.model_hash={p.relative_to(tmp/"p1").as_posix():file_hash(p) for p in sorted((tmp/"p1").rglob("*"))
                         if p.is_file() and p.suffix in (".json",".py",".csv")}
        self.ghz={}
        for n in ("cpu_npu_profiles","gpu_profiles"):
            with (tmp/"p1/config"/(n+".csv")).open(encoding="utf8",newline="") as f:
                for r in csv.DictReader(f):
                    dom=r.get("domain","gpu")
                    self.ghz[dom,int(r["k"])]=float(Fraction(r["MHz"])/1000 if dom=="gpu" else Fraction(r["GHz"]))
        self._physical={};self._problems={};self._indices={}

    def table(self,name):
        if name not in self._tables:
            path=OUT/"tables"/(name+".csv");self.sources.add(path)
            with path.open(encoding="utf-8-sig",newline="") as f:self._tables[name]=list(csv.DictReader(f))
        return self._tables[name]

    def read_json(self,path):
        self.sources.add(path)
        return json.loads(path.read_bytes())

    def iter_rows(self,name):
        path=OUT/"tables"/(name+".csv");self.sources.add(path)
        with path.open(encoding="utf-8-sig",newline="") as f:yield from csv.DictReader(f)

    def sample_rep(self,c,a):
        row=self.reps[c,a]
        if row.get("plan"):return int(row["rep"])
        return next((i for i in (1,2,3) if (c,a,i) in self.cells and self.cells[c,a,i].get("started","1")!="0"),None)

    def values(self,c,a):
        return [float(r["J"]) for i in (1,2,3) if (r:=self.cells.get((c,a,i))) and r["safe"]=="1"]

    def savings(self,good,bad):
        chosen={}
        for c in FLOWS:
            x,y=self.values(c,good),self.values(c,bad)
            if len(x)>=2 and len(y)>=2:
                v=(1-median(x)/median(y))*100;chosen[c]=v
                assert np.isclose(v,float(self.pairs[c,good,bad]["saving_pct"]),atol=1e-9)
            else:assert not self.pairs.get((c,good,bad),{}).get("saving_pct")
        return chosen

    def problem(self,c):
        if c not in self._problems:
            q=CASE[c];path=REG/"inputs"/q["input"];self.sources.add(path)
            assert file_hash(path)==q["input_sha256"]
            self.model.CFG["instances"][q["case"]]=[list(q["word"]),1,35,1]
            p=self.model.Problem(q["case"])
            with path.open(encoding="utf-8-sig",newline="") as f:rows=list(csv.DictReader(f))
            assert len(rows)==len(p.req)==q["requests"]
            for r,s in zip(rows,p.req):
                assert r["kind"]==s["kind"] and r["stream"]==s["stream"] and int(r["release_tick"])==s["release_tick"] and int(r["deadline_tick"])==s["deadline_tick"]
            self._problems[c]=p
        return self._problems[c]

    def physical(self,c,a):
        row=self.reps[c,a];key=c,a
        if not row.get("plan"):return None
        if key in self._physical:return self._physical[key]
        folder=OUT/"physical"/c
        if c not in self._indices:self._indices[c]=self.read_json(folder/"index.json")
        db=self._indices[c];planid=row["plan"];rec=db["plans"][planid]
        cell=self.cells[c,a,int(row["rep"])]
        assert cell["plan"]==planid
        sh=cell["certificate_sha256"]
        cert_tar,cm=db["certificates"][sh]
        chunks=defaultdict(set);chunks[cert_tar].add(cm);chunks[rec["archive"]].add(planid+"/plan")
        for b in rec["blocks"]:chunks[db["blocks"][b]].add("blocks/"+b)
        blobs={}
        for tar,need in chunks.items():
            path=folder/tar;self.sources.add(path)
            with tarfile.open(path,"r|") as tf:
                for m in tf:
                    if m.name in need:blobs[m.name]=zlib.decompress(tf.extractfile(m).read())
        raw=blobs[planid+"/plan"];assert hash_bytes(raw.strip())==planid and hash_bytes(raw)==rec["plan_sha"]
        assert hash_bytes(blobs[cm])==sh
        plan=json.loads(raw);cert=json.loads(blobs[cm]);met=cert["metrics"]
        assert cert["plan_sha256"]==planid and met["status"]=="SAFE" and plan["case"]==CASE[c]["case"]
        assert np.isclose(met["E_J"],float(row["J"])) and all(np.isclose(met[k],float(row[k])) for k in PARTS)
        assert np.isclose(sum(met[k] for k in PARTS),met["E_J"],rtol=0,atol=1e-8)
        raw=b"".join(blobs["blocks/"+b] for b in rec["blocks"])
        assert hash_bytes(raw)==rec["trace_sha"]==cell["trace_sha256"]
        tr=np.frombuffer(raw,dtype=np.float64).reshape(rec["shape"]);p=self.problem(c)
        assert tr[0,0]==0 and tr[-1,1]==p.horizon and np.array_equal(tr[1:,0],tr[:-1,1])
        assert np.allclose(tr[0,14:18],p.initial) and np.array_equal(tr[1:,14:18],tr[:-1,18:22])
        assert max(met["peak_hi"])<=80 and np.all(tr[:,18:22]<=np.asarray(met["peak_hi"])+1e-8)
        events,switches,_=self.model.event_arrays(p,plan["rows"],{tuple(x) for x in plan["low"]})
        assert np.array_equal(events,tr[:,:14]) and switches==[tuple(v) for v in cert["switches"]]
        clocks={}
        for j,dom in enumerate(DOMAINS):
            ticks=[0];states=[0]
            for begin,end,d,old,new in switches:
                if d==j:
                    assert states[-1]==old;ticks.append(end);states.append(new)
            ticks.append(p.horizon);states.append(states[-1])
            clocks[dom]=(np.asarray(ticks)/10000,[self.ghz[dom,k] for k in states])
        self._physical[key]=(tr,clocks,met)
        return self._physical[key]
