"""Fit conditional asymmetric package proxies before screening any tasks."""
from dataclasses import replace
from itertools import product
import numpy as np
from scipy.optimize import least_squares

from common import OUT,R,dump_csv,dump_json
from models import Electric, Network, coupling, modes, nx

U=np.array([1/3]*3+[0.]*3)
TARGET=np.array([.165,1.543])
NAMES=("cpu","gpu","dla","die","sink","pcb")
W=np.zeros((6,4))
W[:3,:3]=np.eye(3)
W[3,3], W[5,3]=.65,.35

def assemble(name,local,mutual,private,ports,external):
    edges=[(i,3,local[i]) for i in range(3)]
    edges.extend((i,j,1/g) for (i,j),g in zip(((0,1),(0,2),(1,2)),mutual) if g>0)
    edges.extend((i,4,1/g) for i,g in enumerate(private) if g>0)
    edges.extend([(3,4,ports[0]),(3,5,ports[1])])
    g=coupling(6,edges,{4:1/external,5:1/3})
    net=Network(name,NAMES,g,np.array([.55,.55,.55,1.4,27.,6.]),W,(0,1,2),((5,85.),),
                4,5,external=external)
    return net,edges

def port_response(edges,port):
    # Isolate the package. The other reference port stays floating.
    l=coupling(6,edges,{})
    mask=np.arange(6)!=port
    source=np.linalg.solve(l[np.ix_(mask,mask)],U[mask])
    temperature=np.zeros(6)
    temperature[mask]=source
    return np.array([temperature[:3].max(),temperature[:3].mean()])

def half(net,source,target):
    rate,v,w=modes(net)
    dc=np.linalg.solve(net.g,source)
    scale=v[target]*(w@dc)
    end=dc[target]
    assert end>0
    t=np.geomspace(.000001,1000,256)
    y=-np.expm1(-t[:,None]*rate)@scale
    idx=np.flatnonzero(y>=.5*end)[0]
    low,high=(t[idx-1] if idx else 0.),t[idx]
    for _ in range(38):
        mid=(low+high)/2
        if -np.expm1(-mid*rate)@scale < .5*end:
            low=mid
        else:
            high=mid
    return (low+high)/2

def pair_halves(net):
    q=np.eye(6)[1]-np.eye(6)[2]
    return np.array([half(net,q,1),half(net,-q,2)])

def fit(name,local,mutual=(0.,0.,0.),private=(0.,0.,0.),compatible=True,external=1.):
    def config(ports):
        return assemble(name,local,mutual,private,ports,external)
    def residual(port_logs):
        _,e=config(np.exp(port_logs))
        return (np.array([port_response(e,4)[0],port_response(e,5)[0]])-TARGET)/TARGET

    if compatible:
        answer=least_squares(residual,np.log([.07,1.45]),bounds=(np.log(.0001),np.log(6)),
                             ftol=1e-12,xtol=1e-12,gtol=1e-12)
        ports=np.exp(answer.x)
    else:
        ports=np.array([.05,1.25])
    net,edges=config(ports)
    try:
        def match_caps(logs):
            capacities=net.c.copy()
            capacities[1:3]=np.exp(logs)
            return np.log(pair_halves(replace(net,c=capacities))/.55)
        caps=least_squares(match_caps,np.log([.5,.5]),bounds=(np.log(.002),np.log(8)),gtol=1e-11)
        net.c[1:3]=np.exp(caps.x)
    except (AssertionError,IndexError):
        pass
    top,board=port_response(edges,4),port_response(edges,5)
    net.package_top=top[0]
    net.package_board=board[0]
    data=dict(name=name,registered_route="compatible" if compatible else "open",
              top_mean=top[1],board_mean=board[1],edges=[list(x) for x in edges],
              fit_ok=bool(max(abs(np.r_[top[0],board[0]]-TARGET)) <= 2e-6))
    if compatible:
        assert data["fit_ok"],(name,top,board)
    return net,data

def catalog():
    nets={}
    receipts={}
    base=nx("extended",transfer=.25,half=.55,external=1.)
    nets["symmetric"]=replace(base,name="symmetric")
    # Reconstruct the inherited package-port definition from its conductance.
    upper=np.triu_indices(6,1)
    e=[(int(i),int(j),float(-1/base.g[i,j])) for i,j in zip(*upper) if base.g[i,j]<0.]
    r=dict(name="symmetric",registered_route="compatible",top_mean=port_response(e,4)[1],
           board_mean=port_response(e,5)[1],edges=[list(x) for x in e],fit_ok=True)
    receipts["symmetric"]=r
    variants=[
      ("gpu_local",(.12,.398,.19),(0.12,.08,.07),(0.,0.,0.),True,1.),
      ("dla_local",(.14,.18,.403),(.07,.15,.08),(0.,0.,0.),True,1.),
      ("cpu_local",(.405,.15,.18),(.09,.11,.09),(0.,0.,0.),True,1.),
      ("cross_asym",(.285,.285,.285),(1.8,.32,.055),(0.,0.,0.),True,1.),
      ("sink_asym",(.39,.34,.37),(.12,.15,.18),(.30,2.2,.65),True,1.),
      ("composite",(.13,.46,.26),(.07,1.40,.38),(.2,.05,.7),True,1.),
      ("near_bound",(.02,.49,.02),(0.,0.,0.),(0.,0.,0.),True,1.),
      ("open_gpu",(.28,2.15,.77),(.18,.30,.04),(.0,.00,.12),False,1.),
      ("open_dla",(.34,.86,2.7),(.25,.07,.05),(.0,.04,.0),False,1.),
    ]
    for name,local,mutual,private,compatible,external in variants:
        nets[name],receipts[name]=fit(name,local,mutual,private,compatible,external)
    for value in (1.55,2.):
        ident="open_155" if value==1.55 else "open_200"
        net=nx("enhanced",transfer=value,half=.55,external=1.)
        nets[ident]=replace(net,name=ident)
        edges=[(int(i),int(j),float(-1/net.g[i,j])) for i,j in zip(*upper) if net.g[i,j]<0.]
        receipts[ident]=dict(name=ident,registered_route="open",top_mean=port_response(edges,4)[1],
                            board_mean=port_response(edges,5)[1],edges=[list(x) for x in edges],fit_ok=False)
    for name in ("symmetric","composite","open_gpu"):
        n=nets[name]
        for tag,ext in (("strong",.6),("weak",1.4)):
            ident=f"{name}_{tag}"
            g=n.g.copy()
            g[4,4]+=1/ext-1/n.external
            nets[ident]=replace(n,name=ident,g=g,external=ext)
            receipts[ident]=receipts[name]|{"name":ident}
    # Match the hottest uniform source under the actual boundary to the symmetric baseline.
    benchmark=float(np.max(np.linalg.solve(base.g,U)[:3]))
    for name in ("sink_asym","composite"):
        raw=nets[name]
        low,high=.15,5.
        for _ in range(42):
            ext=(low+high)/2
            g=raw.g.copy()
            g[4,4]+=1/ext-1/raw.external
            if max(np.linalg.solve(g,U)[:3])<benchmark:
                low=ext
            else:
                high=ext
        ident=name+"_matched"
        assert abs(max(np.linalg.solve(g,U)[:3])-benchmark)<1e-8
        nets[ident]=replace(raw,name=ident,g=g,external=ext)
        receipts[ident]=receipts[name]|{"name":ident}
    return nets,receipts

def check():
    nets,reference=catalog()
    physical,responses=[],[]
    model_rows=[]
    el=Electric("MAXN",("ResNet50","UNet"))
    for name,n in nets.items():
        g,c=n.g,n.c
        dc=np.linalg.inv(g)
        assert np.allclose(g,g.T) and min(c)>0 and min(g.sum(1))>=-1e-10
        assert np.max(g-np.diag(g.diagonal()))<=1e-12 and np.max(abs(g@dc-np.eye(6)))<1e-10
        assert dc.min()>=-1e-10
        uniform=dc@U
        provenance=reference[name]
        gt,dt=dc[1,1]-dc[1,2],dc[2,2]-dc[2,1]
        phases=pair_halves(n)
        row=dict(model=name,route=provenance["registered_route"],external_K_W=n.external,
                 top_peak_K_W=n.package_top,top_mean_K_W=provenance["top_mean"],
                 board_peak_K_W=n.package_board,board_mean_K_W=provenance["board_mean"],
                 top_residual=n.package_top-.165,board_residual=n.package_board-1.543,
                 uniform_peak_K_W=max(uniform[:3]),uniform_mean_K_W=np.mean(uniform[:3]),
                 gpu_self=dc[1,1],dla_self=dc[2,2],gpu_from_dla=dc[1,2],dla_from_gpu=dc[2,1],
                 gpu_transfer=gt,dla_transfer=dt,gap=gt+dt,gpu_half_s=phases[0],dla_half_s=phases[1],
                 reciprocal_error=abs(dc[1,2]-dc[2,1]),slowest_s=1/min(modes(n)[0]))
        physical.append(row)
        model_rows.append(provenance|dict(thermal=row,nodes=n.nodes,G=g.tolist(),C=c.tolist(),injection=n.injection.tolist()))
        for fkind,ambient in product(R["feedback"],R["ambient_C"]):
            for f,b in el.slopes(fkind).items():
                gain=b*dc[1,1]
                idle=el.base((f,el.clocks[1][-1]))[1]+b*(ambient-70)
                assert min(np.linalg.eigvalsh(n.matrix(b)))>0 and gain<1 and idle>=0
                responses.append(dict(model=name,feedback=fkind,gpu_MHz=f,ambient_C=ambient,
                                      loop_gain=gain,minimum_gpu_idle_W=idle))
    dump_csv("physical.csv",physical)
    dump_csv("physical_stability.csv",responses)
    dump_json("models.json",model_rows)
    bounds=[dict(metric="max",common_K_W=x,bound_one_direction_K_W=3*(.165-x),
                 bound_gpu_dla_gap_K_W=6*(.165-x)) for x in (0,.02,.05,.08,.10,.15)]
    bounds += [dict(metric="mean_star",common_K_W=x,bound_one_direction_K_W=9*(.165-x),
                    bound_gpu_dla_gap_K_W=9*(.165-x)) for x in (0,.02,.05,.08,.10,.15)]
    dump_csv("conditional_bounds.csv",bounds)
    print("Physical cases",len(physical),flush=True)

if __name__=="__main__":
    check()
