"""Independent direct matrix exponential energy replay of every delivered witness."""
from platform_x1 import *
from functools import lru_cache
from evaluate import OUT,write

def direct(plant,L,ini,transition):
    z=np.r_[ini,1.,0.]
    peak=35+max(ini[px.obs])
    for dt,row in zip(np.diff(L[0]),L[1]):
        z=transition(int(dt),tuple(row))@z
        peak=max(peak,35+max(z[px.obs]))
    return z[9],peak

def verify():
    report={}
    previous={}
    literature=ARCH.parent/"X1_literature_adaptation"
    reference=json.loads((literature/"adapt_results.json").read_text())["records"]
    oldplans=json.loads((literature/"adapt_plans.json").read_text())
    for case in REG["cases"]:
        cid=case["id"]
        r=json.loads((OUT/(cid+".json")).read_text())
        plant,entry,ini,h=plant_entry(case)
        assert h["safe"]==r["history"]["safe"] and np.allclose(ini,r["entry_rise_K"])
        j,H=jobs(case["counts"],case["scene_s"])
        assert schedule_hash(j)==r["jobs_sha256"]
        if not h["safe"]:
            assert not r["arms"]
            continue
        plans=json.loads((OUT/(cid+"_plans.json")).read_text())
        @lru_cache(None)
        def transition(dt,data):
            row=np.array(data)
            A=np.zeros((10,10))
            b=plant.beta*row[8:]
            A[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None]
            A[:8,8]=row[:8]/plant.C
            A[9,:8]=b
            A[9,8]=row[:8].sum()+.3
            return expm(A*(dt/10000))
        residual=[]
        for key,p in plans.items():
            p=np.array(p,np.int64)
            assert schedule_hash(p)==key and p[:,0].min()>=0 and p[:,0].max()<=11
            cm.validate(j,p,H,entry)
            L=cm.ledger(j,p,H,entry)
            e,pk=direct(plant,L,ini,transition)
            v,_=cm.evaluate(case["plant"],L,ini)
            for m,a in r["arms"].items():
                if a.get("id")!=key:continue
                de=abs(e-a["J"])
                assert a["safe"] and v["safe"] and v["unc"]==0 and a["upper"]<=80+1e-7
                assert de<1e-6 and abs(pk-a["peak"])<1e-5
                assert abs(ref_fast(j,p,H,entry)-a["reference_J"])<1e-7
                assert a["J"]>=r["lower_J"]-1e-7
                residual.append(de)
        for m,a in r["arms"].items():
            assert a["certs"]<=REG["full_certificates_per_method"]
            if "candidates" in a:
                assert len(a["candidates"])==a["certs"]
                winners=[v["J"] for v in a["candidates"] if v["safe"]]
                if winners and not a["timeout"]:assert abs(min(winners)-a["J"])<1e-8
            if a["safe"]:assert a["id"] in plans
        report[cid]={"plans":len(plans),"safe_arm_results":len(residual),"max_abs_energy_error_J":max(residual,default=0)}
        # R01 is identical to the cold historical symmetric plant and service.
        if cid=="R01":
            rr=next(x for x in reference if x["rates"]==[80,120] and x["history"]=="cold" and x["model"]=="sym")
            for m,a in rr["methods"].items():
                if a["safe"]:
                    p=np.array(oldplans[a["id"]]["plan"],np.int64)
                    cm.validate(j,p,H,entry)
                    e,pk=direct(plant,cm.ledger(j,p,H,entry),ini,transition)
                    previous[m]=e-a["J"]
                    assert abs(previous[m])<1e-6
        transition.cache_clear()
        print("verified",cid,len(plans),flush=True)
    write(ROOT/"verification.json",{"current":report,"historical_R01_energy_residual_J":previous})

if __name__=="__main__":verify()
