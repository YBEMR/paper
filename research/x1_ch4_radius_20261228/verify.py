"""Independent calendar, interval/thermal and energy audit of the archived winners."""
from pathlib import Path
import sys,os,hashlib,multiprocessing
ROOT = Path(__file__).resolve().parent
pilot = Path(os.environ["EXACT_ROOT"])/"research/x1_ch3_simplified_candidate_20261217/pilot"
sys.path[:0]=[str(ROOT),os.environ["X1_LIBS"],str(pilot)]
import bundle as records
sys.path.insert(0,str(records.BASE))
import design
import review as rv
from review import np
assert Path(rv.__file__).resolve()==pilot/"review.py"
m=design.checked()


def audit(item):
    t,d=item
    c=m["cases"][t]
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    j,H=rv.calendar(c)
    jobs=rv.digest(j)
    cl,ini=rv.initial(*key[:2],c["history_period"],c["entry_clock"])
    inlet=35+max(ini[rv.OBS])
    assert inlet<=80
    checked={}
    result=[]
    for a,x in d["arms"].items():
        if "jobs" in x:
            assert x["jobs"]==jobs and abs(x["inlet"]-inlet)<1.e-6
        w=x["winner"]
        if not w:continue
        p=np.asarray(d["plans"][w],dtype=np.int64).T.copy()
        assert p.shape==(len(j),3) and rv.digest(p)==w
        q=x["cert"][w]
        assert hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==q[4]
        if w not in checked:
            ticks,codes,_=rv.ledger(j,p,H,cl,key)
            checked[w]=rv.integrate(key,ticks,codes,ini,c["limit_C"])
        J,peak,upper,_,_=checked[w]
        err=[float(abs(u-v)) for u,v in zip((J,peak,upper),q[1:4])]
        assert upper<=80 and max(err)<1e-6,(t,a,err)
        result.append((m["meta"][t]["group"],a,*err,float(upper)))
    assert set(checked)==set(d["plans"])
    return result


if __name__=="__main__":
    rows=list(records.read())
    assert len(rows)==4450 and {t for t,d in rows}==set(m["cases"])
    rows.sort(key=lambda item:(m["cases"][item[0]]["ambient_C"],len(m["cases"][item[0]]["counts"][0])))
    sums={(g,a):dict(group=g,arm=a,winners=0,err_J=0.,err_peak_C=0.,err_upper_C=0.,max_upper_C=0.)
          for g in records.GROUPS for a in records.ARMS}
    with multiprocessing.get_context("fork").Pool(int(os.environ.get("REVIEW_CPUS","4"))) as pool:
        for i,res in enumerate(pool.imap(audit,rows,chunksize=12),1):
            for g,a,*stats in res:
                s=sums[g,a]
                s["winners"]+=1
                for k,v in zip(("err_J","err_peak_C","err_upper_C","max_upper_C"),stats):
                    s[k]=max(s[k],v)
            if i%500==0: print(i,"checked",flush=True)
    assert sum(r["winners"] for r in sums.values())==sum(bool(y["winner"]) for t,d in rows for y in d["arms"].values())
    records.write("verification",list(sums.values()))
    print("PASS",sum(r["winners"] for r in sums.values()),"winner audits")
