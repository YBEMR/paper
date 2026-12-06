"""Replay winners, reconstruct the full-window ledger and check the direct frequency DP."""
import gzip
import itertools
import json
import sys
from types import SimpleNamespace
from run import archive, Study, HERE, CFG, x, np
from transfer import moments
from p1_dvfs import device
sys.path.insert(0,str(HERE.parent/"prefinal_quality"))
from audit_energy import Audit


def brute():
    rng=np.random.default_rng(4501)
    count=0
    for i in range(12):
        kinds=np.array([0,1,0,1])
        ready=np.array([1,16,29,48])
        limit=ready+19-(i%3)
        dur=rng.integers(5,15,(2,3))
        idle=np.array([.2,.45,.8])
        act=rng.uniform(.5,2,(2,3))
        slope=rng.uniform(.002,.012,(2,3))
        ib=np.array([.001,.002,.003])
        H=80
        I=np.arange(H+1,dtype=float)**2/90000
        initial=i%3
        def cost(path):
            value=0.
            last,old=0,initial
            for k,a,b,f in zip(kinds,ready,limit,path):
                start=max(a,last+5*(old!=f));end=start+dur[k,f]
                if end>b:return np.inf
                value+=(idle[old]*(start-last)+(idle[f]+act[k,f])*(end-start))/10000+.000375*(old!=f)
                value+=ib[old]*(I[start]-I[last])+slope[k,f]*(I[end]-I[start])
                last,old=end,f
            return value+idle[old]*(H-last)/10000+ib[old]*(I[H]-I[last])
        opt=min(cost(path) for path in itertools.product(range(3),repeat=4))
        got=device(kinds,ready,limit,initial,0,3,H,I,dur,idle,ib,act,slope)
        assert np.isclose(cost(got),opt,atol=1e-12,rtol=0) if len(got) else np.isinf(opt)
        count+=1
    return count


def unpack(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def main():
    verified=[]
    for case in dict.fromkeys(CFG["primary"]+CFG["validation"]+CFG["targeted_followup"]["cases"]):
        paths=[*sorted((HERE/"runs"/case).glob("*.json.gz")),*sorted((HERE/"x1_runs"/case).glob("*.json.gz"))]
        if not paths:continue
        old=archive(case)
        study=Study(old["case"])
        checked={}
        checker=Audit(SimpleNamespace(plant=study.plant,entry=study.entry,ini=study.ini,j=study.j,H=study.H))
        for path in paths:
            r=unpack(path)
            assert r["jobs_hash"]==old["jobs_hash"]
            if path.name=="X1.json.gz":
                r=dict(r,winner=r["current"],certificates={r["current"]:r["certificate"]})
            cs=r["certificates"];assert len(cs)<=24 and not r.get("timeout")
            safe=[k for k,v in cs.items() if v["safe"]]
            key=min(safe,key=lambda k:(cs[k]["J"],k),default=None)
            assert key==r["winner"]
            for before,after in r.get("dp",[]):
                assert cs[before]["mapping"]==cs[after]["mapping"]
            if key and key not in checked:
                plan=r.get("plan")
                if plan is None:
                    # Reused X1 map-prefix winners can be intermediate proposals in the original file.
                    plan=old["plans"].get(key)
                assert plan is not None, (case,key)
                plan=np.asarray(plan);v=cs[key]
                assert x.schedule_hash(plan)==key
                error=checker.check(plan,v)
                L=x.cm.ledger(study.j,plan,study.H,study.entry)
                mu,_,_=moments(study.j,plan,0,study.H,study.entry,x.px.idle,x.px.ib,x.px.act,x.px.bs)
                widths=np.minimum(2500,study.H-np.arange(len(mu))*2500)
                assert np.allclose(widths@mu,np.diff(L[0])@L[1],atol=2e-6,rtol=0)
                checked[key]=error
        verified.append(dict(case=case,records=len(paths),unique_plans=len(checked),max_error_J=max(checked.values(),default=0.)))
    (HERE/"audit.json").write_text(json.dumps(dict(dp_fixtures=brute(),cases=verified),indent=2)+"\n",encoding="utf8")
if __name__=="__main__":main()
