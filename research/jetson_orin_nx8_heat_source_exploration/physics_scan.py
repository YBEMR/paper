"""Build positive reciprocal networks and prespecify directional interventions."""
from dataclasses import dataclass, replace
from itertools import product
import json

import numpy as np
from scipy.optimize import least_squares

from io_heat import BASE,CAL,OUT,PRE,R,digest,save,write
from electrical import AlignedElectric
from models import Network
from physics import TARGET,U,assemble,pair_halves,port_response

@dataclass(frozen=True)
class Setting:
    name: str
    family: str
    model: str
    route: str
    background: str="original"
    gamma: str="equal"
    profile: str="jpe_central"
    feedback: str="zero"

def inherited():
    raw=json.loads((PRE/"results/models.json").read_text(encoding="utf8"))
    out={}
    for d in raw:
        if d["name"] not in R["base_networks"]:
            continue
        nodes=tuple(d["nodes"])
        net=Network(d["name"],nodes,np.array(d["G"]),np.array(d["C"]),np.array(d["injection"]),
                    (0,1,2),((nodes.index("pcb"),R["pcb_C"]),),nodes.index("sink"),nodes.index("pcb"),
                    external=d["thermal"]["external_K_W"])
        out[net.name]=(net,d["edges"],d["registered_route"],None,None)
    assert set(out)==set(R["base_networks"])
    return out

def branch(name,local,half,route,external=1.):
    required=np.array(TARGET)-max(local)/3
    ports=required if route=="compatible" else np.array([.05,1.25])
    if np.any(ports<=0):
        return None
    net,edges=assemble(name,local,(0.,0.,0.),(0.,0.,0.),ports,external)
    def fit(logs):
        c=net.c.copy()
        c[1:3]=np.exp(logs)
        return np.log(pair_halves(replace(net,c=c))/half)
    approx=.8*half/np.asarray(local[1:])
    sol=least_squares(fit,np.log(approx),bounds=(np.log(.001),np.log(40.)),gtol=1e-10)
    net.c[1:3]=np.exp(sol.x)
    assert max(abs(pair_halves(net)-half))<1e-6
    return net,edges,route,local[2],half

def catalog():
    nets=inherited()
    rejected=[]
    for val,half in product(R["transfer_K_W"],R["half_s"]):
        name=f"dla{val:g}_t{half:g}"
        nets[name]=branch(name,(.25,.25,val),half,"open")
        option=branch(name+"_compat",(.25,.25,val),half,"compatible")
        if option:
            nets[name+"_compat"]=option
        else:
            rejected.append(dict(model=name+"_compat",target_K_W=val,half_s=half,
                reason="nonpositive top-port resistance in fixed-GPU, uncoupled star",
                minimum_top_peak_K_W=max(.25,val)/3,top_target_K_W=TARGET[0]))
    for edge in (.001,.0001):
        name="compat_star_top_"+str(edge)
        local=(.25,.25,3*(TARGET[0]-edge))
        nets[name]=branch(name,local,.55,"compatible")
    for tag,sink in (("strong",.6),("weak",1.4)):
        o,edges,route,response,half=nets["dla8_t0.55"]
        g=o.g.copy()
        g[o.top,o.top]+=1/sink-1/o.external
        name="dla8_"+tag
        nets[name]=(replace(o,name=name,g=g,external=sink),edges,route,response,half)
    return nets,rejected

def backgrounds():
    def weights(chip,local=0.,node=None):
        w=np.zeros(6)
        w[3]=chip*(1-local)
        w[5]=1-chip
        if node is not None:
            w[node]+=chip*local
        return w
    out={"original":weights(.65)}
    for f in R["chip_fractions"]:
        out[f"chip{f:g}"]=weights(f)
    for f,node in product(R["local_fractions"][1:],range(3)):
        out[f"{('cpu','gpu','dla')[node]}{f:g}"]=weights(.65,f,node)
    out["mixed"]=np.array([.065,.065,.065,.455,0,.35])
    assert all(min(w)>=0 and abs(sum(w)-1)<1e-12 for w in out.values())
    return out

def gammas():
    out={"equal":(1.,1.,1.,1.)}
    for which in ("Ag","Bg","Ad","Bd","split"):
        out["supported_"+which]=which
        for x in R["gamma_open"]:
            weights=np.ones(4)
            inds={"Ag":[0],"Bg":[1],"Ad":[2],"Bd":[3],"split":[1,2]}[which]
            weights[inds]=x
            out[f"{which}_{x:g}"]=tuple(weights)
    return out

def settings(nets):
    out=[]
    def add(name,family,model,**kw):
        out.append(Setting(name,family,model,nets[model][2],**kw))
    for m in R["base_networks"]:
        add(m,"base",m)
    for model in nets:
        if model not in R["base_networks"] and not model.endswith(("weak","strong")):
            add(model,"DLA",model)
    for x in backgrounds():
        if x!="original":
            add("bg_"+x,"background","dla_local",background=x)
    for x in gammas():
        if x!="equal":
            add("gamma_"+x,"gamma","dla_local",gamma=x)
    for m in ("symmetric","dla8_t0.55"):
        for f in ("uniform","freq"):
            add(m+"_"+f,"feedback",m,feedback=f)
    for profile in R["profiles"]:
        if profile!="jpe_central":
            add(profile,"electrical","symmetric",profile=profile)
    for model in ("dla5_t0.55","dla8_t0.55"):
        for tag,kw in (("bg",dict(background="dla0.5")),("gamma",dict(gamma="split_1.5")),
                ("temp",dict(feedback="freq")),("all",dict(background="dla0.5",gamma="split_1.5",feedback="freq")),
                ("bg_control",dict(background="gpu0.5",gamma="split_1.5",feedback="freq"))):
            add(model+"_"+tag,"combined",model,**kw)
    for tag in ("strong","weak"):
        add("combined_"+tag,"combined","dla8_"+tag,background="dla0.5",gamma="split_1.5",feedback="freq")
    assert len(out)==len({s.name for s in out})
    return {s.name:s for s in out}

def with_source(net,variant):
    w=net.injection.copy()
    w[:,3]=backgrounds()[variant]
    return replace(net,injection=w)

def run():
    nets,rejected=catalog()
    variants=settings(nets)
    rows=[]
    objects=[]
    thermal=[]
    elec=AlignedElectric(("ResNet50","UNet"),"jpe_central")
    for net,edges,route,target,half in nets.values():
        g=net.g
        inv=np.linalg.inv(g)
        origin=g.sum(0)
        work=g-np.diag(g.diagonal())
        eig=np.linalg.eigvalsh(g)
        assert min(net.c)>0 and min(origin)>-1e-10 and max(work.flat)<=0
        assert min(eig)>0 and np.max(abs(g-g.T))<1e-12 and min(inv.flat)>=0
        assert np.allclose(net.injection.sum(0),1)
        half_g,half_d=pair_halves(net)
        top=port_response(edges,4)
        board=port_response(edges,5)
        if route=="compatible":
            assert np.allclose([top[0],board[0]],TARGET,atol=2e-6,rtol=0)
        assert np.min(np.linalg.solve(g,net.injection))>=0
        rows.append(dict(model=net.name,route=route,gpu_self=inv[1,1],dla_self=inv[2,2],
            gpu_from_dla=inv[1,2],dla_from_gpu=inv[2,1],gpu_transfer=inv[1,1]-inv[1,2],
            dla_transfer=inv[2,2]-inv[2,1],gpu_half_s=half_g,dla_half_s=half_d,
            target_K_W=target,target_half_s=half,eigen_min=eig[0],
            min_C_F=net.c.min(),min_branch_K_W=min(r for _,_,r in edges),
            uniform_hot_K_W=max((inv@U)[:3]),top_peak_K_W=top[0],top_mean_K_W=top[1],
            board_peak_K_W=board[0],board_mean_K_W=board[1],external_K_W=net.external,
            top_excess_K_W=top[0]-TARGET[0],board_excess_K_W=board[0]-TARGET[1]))
        objects.append(dict(model=net.name,route=route,G=g.tolist(),C=net.c.tolist(),
            edges=edges,external=net.external,injection=net.injection.tolist(),nodes=net.nodes))
        for mode in ("zero","uniform","freq"):
            for f,b in elec.slopes(mode).items():
                minimum=elec.base((f,614.4))[1]+b*(35-70)
                closed=min(np.linalg.eigvalsh(net.matrix(b)))
                assert minimum>=0 and closed>0
                thermal.append(dict(model=net.name,feedback=mode,gpu_MHz=f,beta_W_K=b,
                     min_closed_eigen=closed,loop_gain=b*inv[1,1],gpu_idle_min_W=minimum))
    save("physical.csv",rows)
    save("infeasible_topologies.csv",rejected)
    save("feedback_stability.csv",thermal)
    write("networks.json",objects)
    write("settings.json",[x.__dict__ for x in variants.values()])
    write("backgrounds.json",{k:v.tolist() for k,v in backgrounds().items()})
    write("gamma.json",gammas())
    paths=[CAL/"inputs/user_readings.csv",CAL/"REGISTRATION.json",CAL/"electrical.py",
           CAL/"results/timing_recertification.csv",CAL/"results/thermal_rankings.csv.gz",
           PRE/"results/models.json",PRE/"results/flows.json",PRE/"frequency.py",
           BASE/"study.py",BASE/"models.py",PRE.parent/"jetson_three_factor_exploration/dp_native.py"]
    write("frozen_hashes.json",{str(p.relative_to(PRE.parent)).replace(chr(92),"/"):digest(p) for p in paths})
    print(len(nets),"legal networks;",len(rejected),"infeasible star targets;",len(variants),"settings",flush=True)

if __name__=="__main__":
    run()
