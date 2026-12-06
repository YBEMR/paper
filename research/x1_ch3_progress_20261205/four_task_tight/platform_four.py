"""Four-task Xavier transfer. Install once per isolated process before compiling X1 kernels."""
import csv
import json
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"formal_energy"))
import formal
from formal import x,px,np
import benchmark,common,retime,run_adapt
from joint_plant import JointPlant

CFG=json.loads((HERE/"design.json").read_text())
NAMES=CFG["task_names"]
def build(profile):
    anchors=np.asarray(CFG["xavier_latency_ms"])
    eff=CFG["batch1_images_per_J_approx"]
    duration=list(px.dur.copy()); activity=list(px.act.copy()); slope=list(px.bs.copy())
    for i in (2,3):
        dd=[];aa=[];bb=[]
        for u,sl in enumerate([slice(0,8),slice(8,12)]):
            # Transfer the geometric mean of both donor normalized timing curves.
            shapes=px.dur[:2,sl]/px.dur[:2,sl][:,-1,None]
            ticks=np.ceil(10*anchors[i,u]*np.sqrt(shapes.prod(axis=0))-1e-10).astype(int)
            factor=eff["VGG19"]/eff[NAMES[i]]*anchors[0,u]/anchors[i,u]
            if u:factor*=CFG["dla_activity_multiplier"][profile]
            dd.extend(ticks);aa.extend(px.act[0,sl]*factor)
            bb.extend(px.ib[sl]+(px.bs[0,sl]-px.ib[sl])*factor)
        duration.append(dd);activity.append(aa);slope.append(bb)
    return np.array(duration),np.array(activity),np.array(slope)

def export():
    with (HERE/"parameters.csv").open("w",newline="",encoding="utf8") as out:
        w=csv.writer(out);w.writerow(["profile","task","device","clock_MHz","duration_ms","idle_W_35C","incremental_W_35C","device_active_W_35C","idle_W_per_K","device_active_W_per_K_before_plant_beta"])
        for profile in CFG["dla_activity_multiplier"]:
            dur,act,bs=build(profile)
            for k,name in enumerate(NAMES):
                for f,clock in enumerate(np.r_[px.fg,px.fd]):
                    w.writerow([profile,name,"GPU" if f<8 else "DLA",clock,dur[k,f]/10,px.idle[f],act[k,f],act[k,f]+px.idle[f],px.ib[f],bs[k,f]])

def activate(profile):
    # The archive uses module-global arrays read by Numba at first specialization.
    # All aliases below point to the same freshly built read-only profile in this worker.
    dur,act,bs=build(profile)
    for module in (px,common,benchmark,run_adapt,retime):
        module.dur=dur;module.act=act;module.bs=bs;module.inc=act*dur/10000
    return JointPlant(x.VAR[CFG["plant"]])

def workload(counts,seconds,dl,tail):
    rows=[]
    for scene,n in enumerate(counts):
        for k,rate in enumerate(n):
            rows.extend((scene*seconds*10000+((4*i+k)*10000+4*rate-1)//(4*rate),k)
                        for i in range(rate*seconds))
    out=[]; free=0
    for rel,k in sorted(rows):
        start=max(rel,free);free=start+3
        out.append([rel,k,rel+dl,start,free])
    return np.asarray(out,dtype=np.int64),seconds*len(counts)*10000+tail

def indices(j):
    result=np.empty(len(j),int)
    for k in range(4):
        mask=j[:,1]==k
        _,counts=np.unique(j[mask,0]//10000,return_counts=True)
        result[mask]=np.arange(sum(mask))-np.repeat(np.cumsum(counts)-counts,counts)
    return result

if __name__=="__main__":export()
