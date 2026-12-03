"""Vary only the registered deadline, window, or physical profile axes."""

from dataclasses import replace
import inspect
from pathlib import Path
import json
import sys
import textwrap

import numpy as np

HERE=Path(__file__).resolve().parent
MIG=HERE.parent/"jetson_orin32_ch3_migration"
sys.path.insert(0,str(MIG))
import runtime as previous
import search as search0
import preflight as preflight0
from runtime import Action, CASES, CARRY, E, EPS, GUARD, Replay, Schedule, ledger, setup, stages
from engine import make_stream, fixed, recurrence, SERVICE, save
from thermal import Thermal, certificate_period, verify_schedule
from startup_audit import run_one
from audit import csv_rows
from binding import bind

REG=json.loads((HERE/"protocol.json").read_text(encoding="utf8"))
NOMINAL=json.loads((HERE/"NOMINAL.json").read_text(encoding="utf8"))
OUT=HERE/"results"
PHYS=("power_family","mode","power","timing","fallback","thermal","ambient_c","rpa","bypass","c_scale")


def nominal(old,axes):
    group={"power":("power_family","power"),"timing":("timing",),
           "thermal":("thermal","bypass","c_scale")}
    return old | {k:NOMINAL[k] for a in axes for k in group[a]}


def configure():
    original={x["case_id"]:x for x in (*CASES,E)}
    ladder=[dict(label=f"{version}_{k}",case=x|({"fallback":"0"} if version!="base" else {}),
                 stage=version,anchor=k,window=w,deadline=tuple(d))
            for k,x in original.items() for version,_,w,d in REG["ladder"]]
    more=[]
    for key in ("P2","P4"):
        for title,axes in (("power_nom",("power",)),("timing_nom",("power","timing")),
                           ("thermal_nom",("power","timing","thermal"))):
            base=original[key]|{"fallback":"0"}
            more.append(dict(label=f"{title}_{key}",case=nominal(base,axes),anchor=key,stage=title,
                             window=1,deadline=(.3,.3)))
    for mode in NOMINAL["mode"]:
        for rpa in NOMINAL["rpa"]:
            x={k:NOMINAL[k] for k in PHYS if k not in ("mode","rpa")}
            name=f"nominal_{mode}_{rpa}"
            more.append(dict(label=name,case=x|dict(mode=mode,rpa=rpa,case_id=name),
                             anchor=name,stage="nominal",window=1,deadline=(.3,.3)))
    return ladder+more


def physical_key(v):
    return tuple(v["case"][k] for k in PHYS)


def model_key(v):
    return physical_key(v)+(tuple(v["deadline"]),v["window"])


def raw_stream(phases,deadline):
    frozen=make_stream("B",phases)
    return replace(frozen,deadline=frozen.release+np.asarray(deadline)[frozen.kind])


def timed_stream(phases,deadline,window):
    raw=raw_stream(phases,deadline)
    if window==2:
        return raw
    # Sort by absolute two-second block, then new one-second block, keeping
    # inherited type/ordinal tie rules. The release timestamps never change.
    cohort=np.floor(raw.release+1e-12).astype(np.int64)
    rate=np.where(raw.kind==0,40,raw.load)
    ordinal=raw.ordinal%rate
    idx=np.lexsort((ordinal,raw.kind,cohort))
    assert np.array_equal(np.sort(raw.release),np.sort(raw.release[idx]))
    return replace(raw,release=raw.release[idx],deadline=raw.deadline[idx],kind=raw.kind[idx],
        load=raw.load[idx],ordinal=ordinal[idx],cohort=cohort[idx],cut=cohort[idx]+1.)


def snapshot(schedule,t):
    # The ordinal names a position in the planning window. For a seam
    # across a change of window size use release-relative identity instead.
    return sorted((x[0],*x[2:]) for x in previous.snapshot(schedule,t))


class VariableReplay(Replay):
    def __init__(self,variant,phases,history):
        case=variant["case"]
        self.window=variant["window"]
        self.tail=max(variant["deadline"])
        super().__init__(case,phases,history)
        self.prefix=() if history is None else (history["action"],)*int(self.offset/self.window)
        prefix=() if history is None else ((history["load"],4),)
        self.stream=timed_stream(prefix+tuple(phases),variant["deadline"],self.window)
        self.cohorts=np.searchsorted(self.stream.cohort,np.arange(int(self.stream.horizon/self.window)+1))
        self.loaded=[a for a,d in phases for _ in range(int(d/self.window))]

    def incumbent(self,actions,keep=False):
        s=self.make(actions)
        verify_schedule(s)
        L=self.slice(s,0,self.horizon+self.tail)
        z,l,h,e,trace=self.thermal.run(L,self.y0,keep)
        from thermal import readings
        return s,readings(l,h,float(max(L[2].sum(axis=1))),e),trace,L,z


def compile_checked(f,ns,edits=(),name=None):
    source=textwrap.dedent(inspect.getsource(f))
    for left,right in edits:
        assert source.count(left)==1,(f.__name__,left)
        source=source.replace(left,right)
    exec(compile(source,f"explicit-window-adapter/{f.__name__}","exec"),ns)
    return ns[name or f.__name__]


def scheduler_methods(variant,dp):
    # Reuse the previous numeric kernel / beam code. Explicitly checked edits
    # expose physical window length and tail, not a change to its ranking.
    ns=dict(vars(previous)) | dict(vars(preflight0)) | dict(vars(search0))
    ns.update(Replay=lambda case,phases,h:VariableReplay(variant,phases,h),snapshot=snapshot,
              continuous_suffix=lambda *args:{},dp_refine=dp)
    compile_checked(Replay.make,ns,[
        ("np.arange(len(seq))*2.","np.arange(len(seq),dtype=float)*self.window"),
        ("float(2*len(seq))","float(self.window*len(seq))"),
        ("==2*seq[j].a","==self.window*seq[j].a"),
        ("==2*seq[j].b","==self.window*seq[j].b")], "make")
    VariableReplay.make=ns["make"]
    compile_checked(preflight0.independent_finite,ns,[
        ("problem.horizon+TAIL","problem.horizon+problem.tail")])
    compile_checked(search0.resource_plane,ns,[
        ("2*rates@stocks","p.window*rates@stocks"),
        ("diff=2*","diff=p.window*"),
        ("2*rates@totals[:,0]+2*","p.window*rates@totals[:,0]+p.window*"),
        ("2*(totals[:,1]","p.window*(totals[:,1]")])
    compile_checked(search0.Candidates,ns,[
        ("utilization/2","utilization/p.window"),("energy/2","energy/p.window"),
        ("coeff*(1.3/2)","coeff*(1.3/self.p.window)")])
    compile_checked(search0.next_prefix,ns,[
        ("start=len(s.seq)*2.","start=len(s.seq)*p.window"),
        ("finish=start+2","finish=start+p.window"),
        ("(TAIL if last","(p.tail if last"),("np.array([2.]),average","np.array([p.window]),average")])
    compile_checked(search0.beam,ns)
    solve=compile_checked(search0.solve,ns,[
        ('refined=beam(p,sampler,"chapter3",frozen,stop-CERT_RESERVE,c,signature)',
         "refined=dp_refine(p,sampler,signature,stop-CERT_RESERVE,c,next_prefix)"),
        ('take(refined[0],"joint_clock_refinement")','take(refined[0],"independent_window_dp")'),
        ("range(0,int(p.horizon),2)","range(0,int(p.horizon),p.window)"),
        ('            counts["refinement_tried"]+=c["tried"]',
         '            counts["refinement_tried"]+=c["tried"]\n            counts["dp_runs"]+=1\n            counts.update({"dp_"+k:c[k] for k in ("joint_proposals","joint_rejected","relaxation_infeasible","nominal_envelope_reject")})'),
        ("    spent=perf_counter()-start","    result_out.update(dp_proposals=counts['dp_joint_proposals'])\n    spent=perf_counter()-start")])
    return solve
