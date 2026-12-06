"""One X1 condition per worker; all policies see the same physical and timing model."""
import argparse
import base64
import gzip
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from policy import choose,distance,local_three,potential,screen,signature

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(PROJECT/"four_task_tight"))
import four
from four import formal,np,x,px
import evaluate
from multirank import rank_scenes

CFG=json.loads((HERE/"design.json").read_text())
SINGLES={"Base":(False,"energy",False),"Local":(True,"energy",False),"Cap2":(False,"cap",False),
         "Unique":(False,"unique",False),"Hybrid":(False,"hybrid",False),"Potential":(False,"energy",True)}


def archive(cid):
    paths=[PROJECT/"multiscene/results",PROJECT/"deadline_quota/results/four/bounded",
           PROJECT/"deadline_quota/results/two/bounded",PROJECT/"formal_energy/results"]
    for folder in paths:
        path=folder/(cid+".json.gz")
        if path.exists():return json.loads(gzip.decompress(path.read_bytes()))
    raise KeyError(cid)


def packed(p,j):
    raw=np.column_stack((p[:,0],p[:,1]-j[:,0],p[:,2]-p[:,1]))
    assert raw.min()>=0 and raw.max()<65536
    return base64.b64encode(raw.astype("<u2").tobytes()).decode()


class Study:
    def __init__(self,c,old=None):
        self.c=c
        self.old=old or {}
        self.four=len(c["counts"][0])==4
        self.menu_cache={}
        if self.four:
            plant,entry,ini,h=x.plant_entry(c)
            if c["history_period"] is None:
                entry=np.asarray(x.cm.old["pair"]);ini=plant.idle(entry)
                h=dict(safe=bool(35+max(ini[px.obs])<80),entry_peak=35+max(ini[px.obs]))
            plant=four.activate(c["profile"])
            x.cm.matrices=px.matrices=plant.mat
            evaluate.average=four.average
            j,H=four.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
        else:
            plant,entry,ini,h,j,H=formal.setup(c)
        self.plant,self.entry,self.ini,self.h,self.j,self.H=plant,entry,ini,h,j,H
        self.width=c["scene_s"]*10000
        self.sections=np.split(j,np.searchsorted(j[:,0],np.arange(1,len(c["counts"]))*self.width))
        self.thermal=plant.beta*np.repeat(ini[1:3],[8,4])
        self.pools={};self.data={};self.plans={};self.refined={}
        self.assign=four.assignment if self.four else x.assignment
        self.index=four.indices if self.four else x.release_index

    def menu(self,count,local):
        cachekey=count,local
        if cachekey in self.menu_cache:return self.menu_cache[cachekey]
        dl,tail=10*self.c["deadline_ms"],10*self.c["tail_ms"]
        func=four.menu if self.four else formal.menu
        args=(count,dl,tail,self.c["profile"],True) if self.four else (count,dl,tail,True,self.c["plant"].split("-")[-1],True)
        if not local:
            recipes=func(*args)
        else:
            # Isolated worker; bypass the frozen function's cache for its untruncated menu.
            old=x.REG["menu_per_pair"]
            try:
                x.REG["menu_per_pair"]=sys.maxsize
                all_recipes=func.__wrapped__(*args)
            finally:
                x.REG["menu_per_pair"]=old
            work=four.workload if self.four else formal.workload
            j,H=work([count],1,dl,tail)
            ix=self.index(j);by_pair=defaultdict(list)
            for q in all_recipes:
                mode=self.assign(j,ix,q)
                p,ok=x.cm.replay(j,mode,H,np.array([0,8]))
                assert ok
                # Occupancy includes the slot used by a clock transition.
                loads=[]
                for dev,initial in ((False,0),(True,8)):
                    ds=p[(p[:,0]>=8)==dev]
                    switch=np.count_nonzero(np.diff(np.r_[initial,ds[:,0]]))
                    loads.append((ds[:,2]-ds[:,1]).sum()+5*switch)
                by_pair[q[:2]].append((round(float(x.ref_fast(j,p,H,np.array([0,8]))),10),
                                         int(max(loads)),signature(mode),q))
            recipes=tuple(sorted(q for group in by_pair.values() for q in local_three(group)))
        self.menu_cache[cachekey]=recipes
        return recipes

    def pool(self,local):
        if local in self.pools:return self.pools[local]
        menus=[];modes=[]
        for n,j in zip(self.c["counts"],self.sections):
            choices=self.menu(tuple(n),local)
            ix=self.index(j);stage={q:self.assign(j,ix,q) for q in choices}
            if len(self.sections)>2:
                distinct={}
                for q in choices:distinct.setdefault((q[:2+len(n)],stage[q].tobytes()),q)
                choices=tuple(distinct.values())
            menus.append(choices);modes.append(stage)
        rank=formal.rank_pairs if len(menus)==2 else rank_scenes
        paths,_=rank(menus,self.plant,self.ini,self.c["scene_s"],"Proposed")
        pool,raw=screen(paths,menus,modes,self.j,self.H,self.entry,x.cm.replay)
        self.pools[local]=(pool,raw)
        return pool,raw

    def certify(self,p):
        k=x.schedule_hash(p)
        if k not in self.data:
            x.cm.validate(self.j,p,self.H,self.entry)
            from_archive=self.old.get("certificates",{}).get(k)
            if from_archive is None:
                L=x.cm.ledger(self.j,p,self.H,self.entry)
                v,_=x.cm.evaluate(self.c["plant"],L,self.ini)
                v=dict(v,reference_J=L[2])
            else:v=from_archive
            self.data[k]={name:v[name] for name in ("J","peak","upper","safe","reference_J")}
            self.data[k]["mapping"]=x.hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()
            self.plans[k]=p
        return k

    def refine(self,k):
        if k not in self.refined:
            p=self.plans[k];L=x.cm.ledger(self.j,p,self.H,self.entry)
            v,tr=x.cm.evaluate(self.c["plant"],L,self.ini)
            assert abs(v["J"]-self.data[k]["J"])<1e-7
            out=x.retime(self.j,p,self.H,self.entry,L,tr*self.plant.beta)
            assert np.array_equal(out[:,0]>=8,p[:,0]>=8)
            self.refined[k]=self.certify(out)
        return self.refined[k]

    def arm(self,spec):
        start=time.perf_counter()
        local,rule,forecast=spec
        pool,raw=self.pool(local)
        selected=choose(pool,rule,CFG["seeds"])
        seeds=[self.certify(s["plan"]) for s in selected]
        safe=[k for k in seeds if self.data[k]["safe"]]
        E=lambda k:self.data[k]["J"]
        credit={k:potential(self.j,self.plans[k],self.width,len(self.sections),self.thermal,px) for k in safe}
        picks=[];used=set()
        for k in sorted(safe,key=lambda k:(E(k)-(credit[k] if forecast else 0),k)):
            mapping=self.data[k]["mapping"]
            if mapping in used:continue
            picks.append(k);used.add(mapping)
            if len(picks)==CFG["proposals"]:break
        proposals=[self.refine(k) for k in picks]
        ids=set(seeds+proposals)
        winner=min((k for k in ids if self.data[k]["safe"]),key=lambda k:(E(k),k),default=None)
        bits=[s["bits"] for s in selected]
        assert len(ids)<=CFG["certificates"] and time.perf_counter()-start<CFG["wall_s"]
        return dict(seeds=seeds,picks=picks,proposals=proposals,winner=winner,certificates=len(ids),
                    credit=credit,raw_paths=raw,pool=len(pool),pool_maps=len({s["bits"] for s in pool}),
                    maps=len(set(bits)),hamming=distance(bits,len(self.j)),unique_hamming=distance(sorted(set(bits)),len(self.j)),
                    score=[s["score"] for s in selected])

    def run(self,arms):
        records={a:self.arm(spec) for a,spec in arms.items()}
        old=self.old.get("methods",{}).get("Proposed",{})
        if "Base" in records and old:
            b=records["Base"]
            assert b["winner"]==old["winner"] and b["seeds"]==[e["id"] for e in old["events"] if e["stage"]=="construct"]
            assert b["picks"]==old.get("seeds_for_joint",[])
        winners={r["winner"] for r in records.values()}-{None}
        return dict(case=self.c,requests=len(self.j),H=self.H,entry=self.entry,initial=self.ini,history=self.h,
                    jobs_hash=x.schedule_hash(self.j),arms=records,certs=self.data,
                    plans={k:packed(self.plans[k],self.j) for k in sorted(winners)})


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("case");ap.add_argument("stage",choices=("singles","combo","validation"))
    args=ap.parse_args()
    old=archive(args.case)
    rules=SINGLES if args.stage=="singles" else json.loads((HERE/"selection.json").read_text())[args.stage]
    study=Study(old["case"],old)
    assert old["jobs_hash"]==x.schedule_hash(study.j) and np.allclose(study.ini,old["initial_rise_K"]) and study.h["safe"]
    record=study.run(rules)
    dest=HERE/"results"/args.stage
    dest.mkdir(parents=True,exist_ok=True)
    path=dest/(args.case+".json.gz");tmp=path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(record,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode(),mtime=0))
    tmp.replace(path)
    print(args.stage,args.case,[(a,round(record["certs"][r["winner"]]["J"],4) if r["winner"] else None) for a,r in record["arms"].items()],flush=True)


if __name__=="__main__":main()
