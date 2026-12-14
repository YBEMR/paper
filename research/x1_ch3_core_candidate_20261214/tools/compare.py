"""Exact decisions and separately reported floating fields. No search or re-ranking."""
import sys, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

# The same absolute tolerance as the existing independent integration check.
# It never enters any ranking, feasibility or temperature decision.
EPS=1e-6

def gap(a,b):
    if a is None or b is None:
        assert a is b,(a,b)
        return None
    d=abs(float(a)-float(b))
    assert math.isfinite(d) and d<EPS,(a,b,d)
    return d

def source_detail(tag,z,old):
    f=HY/"results/inputs"/(old["source"]+".json")
    assert sha(f)==old["source"]
    if z["source"]==old["source"]:return {}
    assert tag in ("heavy_8","four_mix_8")
    g=OUT/"probe"/(tag+"_input.json")
    assert sha(g)==z["source"]
    a,b=data(f),data(g)
    assert a.keys()==b.keys()
    ans={}
    def compare(x,y,path):
        if type(x) is list:
            assert type(y) is list
            for v,w in zip(x,y,strict=True):compare(v,w,path)
        elif type(x) is float:
            assert type(y) is float
            ans[path]=max(ans.get(path,0.),gap(x,y))
        else:
            assert type(x)==type(y) and x==y,(tag,path,x,y)
    for k in a:
        if k in ("initial","blocks","groups"):
            compare(a[k],b[k],k)
        else:assert a[k]==b[k],(tag,k)
    return ans

def audit_reference(tag,z,old):
    fields=("route","source","trace","seeds","picks","joint_results","checks","event_peak_C","certificates")
    flags={k+"_equal":z[k]==old[k] for k in fields}
    assert all(flags[k+"_equal"] for k in ("route","seeds","picks","joint_results","checks"))
    same_host="delivery" in old
    if same_host:
        assert all(flags.values()),(tag,flags)
        assert z["platform"]==old["platform"]
        detail={}
    else:
        assert old["jobs_hash"]==z["delivery"]["jobs_hash"]
        detail=source_detail(tag,z,old)
    if tag in ("heavy_8","four_mix_8"):
        other=data(OUT/"probe"/(tag+".json"))
        assert other["platform"]==z["platform"]
        for k in fields:
            assert other[k]==z[k],(tag,k)
        for k in ("status","winner","plan","jobs_hash","certificate","history"):
            assert other["delivery"][k]==z["delivery"][k],(tag,k)
    max_score=0.
    ta,tb=z["trace"],old["trace"]
    assert ta.keys()==tb.keys()
    for k in ta:
        if k=="consumed" and z["route"] in ("thermal","pair"):
            for x,y in zip(ta[k],tb[k],strict=True):
                assert x[1:]==y[1:]
                max_score=max(max_score,gap(x[0],y[0]))
        else:assert ta[k]==tb[k],(tag,k)
    ca,cb=z["certificates"],old["certificates"]
    assert ca.keys()==cb.keys()
    errors=dict(J=0.,peak=0.,upper=0.,reference_J=0.)
    for key,a in ca.items():
        b=cb[key]
        assert a.keys()==b.keys()
        for k in a:
            if k in errors:errors[k]=max(errors[k],gap(a[k],b[k]) or 0.)
            else:assert a[k]==b[k],(tag,key,k)
    return dict(**flags,reference_host="Linux" if same_host else "Windows",
        reference_source_digest=old["source"],source_float_max_abs=json.dumps(detail,sort_keys=True),
        max_proxy_abs_J=max_score,event_abs_C=gap(z["event_peak_C"],old["event_peak_C"]),
        max_cert_abs_J=errors["J"],max_cert_ref_abs_J=errors["reference_J"],
        max_cert_peak_abs_C=errors["peak"],max_cert_upper_abs_C=errors["upper"],
        same_host_exact=same_host or tag in ("heavy_8","four_mix_8") or None,
        order_equal=True,cert_decisions_equal=True,passed=True)
