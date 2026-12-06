"""Replay frozen winners and separate clock, active, switching and thermal energy."""
import csv
import gzip
import json
from experiment import HERE, PROJECT, formal, np, x


def dump(name, rows):
    with (HERE/name).open("w", encoding="utf-8", newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    parts, requests, traces = [], [], []
    registry = {r["case"]: r for r in csv.DictReader((PROJECT/"final_algorithm/regression.csv").open()) if r["classes"]=="2"}
    for case in ("PHHI","PLHW","D1_25"):
        r = json.loads(gzip.decompress((PROJECT/registry[case]["source"]).read_bytes()))
        plant, entry, ini, h, j, H = formal.setup(r["case"])
        assert x.schedule_hash(j)==r["jobs_hash"]
        methods=r["methods"]
        for arm in ("Proposed","Proposed-no-joint"):
            key=methods[arm]["winner"]
            p=np.array(r["plans"][key])
            x.cm.validate(j,p,H,entry)
            L=x.cm.ledger(j,p,H,entry)
            cert,tr=x.cm.evaluate(r["case"]["plant"],L,ini)
            assert cert["safe"] and abs(cert["J"]-r["certificates"][key]["J"])<1e-7
            duration=H/10000
            dt=np.diff(L[0])/10000
            cpu,gpu,dla=np.dot(dt,L[1][:,:3])
            active=(p[:,2]-p[:,1])/10000*x.px.act[j[:,1],p[:,0]]
            row=dict(case=case,arm=arm,winner=key,J=cert["J"],peak_C=cert["peak"],GPU_requests=int(sum(p[:,0]<8)),
                     DLA_requests=int(sum(p[:,0]>=8)),switches=L[3],CPU_J=cpu,
                     GPU_active_J=sum(active[p[:,0]<8]),DLA_active_J=sum(active[p[:,0]>=8]),
                     clock_base_J=gpu+dla-sum(active)-L[3]*.000375,switch_J=L[3]*.000375,
                     background_J=(.3+.85+.3)*duration,thermal_J=cert["J"]-L[2])
            assert abs(sum(v for k,v in row.items() if k.endswith("_J"))-cert["J"])<1e-7
            parts.append(row)
            for n,((release,kind,deadline,*_), (mode,start,end)) in enumerate(zip(j,p)):
                requests.append(dict(case=case,arm=arm,i=n,kind=kind,release_tick=release,deadline_tick=deadline,
                                     device="DLA" if mode>=8 else "GPU",mode=mode,start_tick=start,end_tick=end))
            clocks=[]
            for u in range(2):
                jobs=p[(p[:,0]>=8)==bool(u)]
                jobs=jobs[np.argsort(jobs[:,1])]
                clocks.append((np.r_[0,jobs[:,1]],np.r_[entry[u],jobs[:,0]]))
            for t in np.unique(np.r_[np.arange(0,H+1,250),H]):
                modes=[seq[np.searchsorted(times,t,side="right")-1] for times,seq in clocks]
                temps=[35+float(np.interp(t,L[0],tr[:,i])) for i in (1,2)]
                traces.append(dict(case=case,arm=arm,time_s=t/10000,gpu_mode=modes[0],dla_mode=modes[1],
                                   gpu_C=temps[0],dla_C=temps[1]))
    dump("physics.csv",parts)
    dump("schedules.csv",requests)
    dump("traces.csv",traces)


if __name__=="__main__":
    main()
