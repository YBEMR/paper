"""Build-time only. Export the active production path and three static Core modules."""
import sys, textwrap
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *

engine=ALG/"engine"
a=REF/'X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic'
f=REF/'formal_energy'
i=REF/'integrated_evaluation'
d=REF/'four_task_tight'
ex=REF/'comprehensive'
src={}
def lines(file,start=1,end=None):
    src[str(file.relative_to(ROOT.parent)).replace("\\","/")]=sha(file)
    return "".join(file.read_text("utf-8-sig").splitlines(keepends=True)[start-1:end])
def put(name,s):
    path=engine/name
    path.parent.mkdir(exist_ok=True,parents=True)
    s="\n".join(r.rstrip() for r in s.strip().splitlines())+"\n"
    if path.suffix==".py":compile(s,name,"exec")
    path.write_text(s,encoding="utf8",newline="\n")
for file in [a/'variants.json',a/'prior_history.json',i/'registration.json',a/'joint_plant.py',
             REF/'deadline_quota/failure_certificate.py',ex/'capacity.py',REF/'mapping_diversity/policy.py']:
    put(file.name,lines(file))
put("four.json",lines(d/"design.json"))
profile=json.loads(lines(REF/'final_algorithm/frozen_profile.json'))
put("profile.json",json.dumps({k:v for k,v in profile.items() if k not in
    ('decision','reference_map_rule','reference_checks','source_commit','algorithm')},indent=2))
px=a/'profile_x1.py'
put('profile_x1.py',lines(px,1,37)+'\nobs=[0,1,2,3,4,6]\n')
cm=a/'common.py'
put('common.py',lines(cm,5,8)+lines(cm,11,45)+lines(cm,124,127)+'''
limit=80.
def evaluate(model,ledger,initial):
    from certification import evaluate as certify
    return certify(model,ledger,initial,limit)
''')
put('benchmark.py','from common import *\n'+lines(a/'benchmark.py',9,20))
put('retime.py',lines(a/'retime.py',1,72).replace('from run_equal import *','from common import *'))
pt=i/'platform_x1.py'
plat=lines(pt,1,12)+'ARCH=ROOT\n'+lines(pt,15,22)+lines(pt,24,79)+'from quota import quotas\n'+lines(pt,113,129)+lines(pt,148,158)
plat=plat.replace('    plant=JointPlant(v)','''    plant=JointPlant(v)
    if case.get("ambient_C",35)!=35:
        plant.ambient=plant.K@np.full(8,case["ambient_C"]-35.)''')
put('platform_x1.py',plat)
fr=d/'four.py'
qt=lines(pt,80,112)
qt=qt[:qt.index('        if analytic:')]+textwrap.indent(textwrap.dedent(qt[qt.index('            values='):qt.index('        G=G0')]),'        ')+qt[qt.index('        G=G0'):]
bf=lines(fr,16,17)+lines(fr,20,43)
bf=bf[:bf.index('                mid=')]+ '                for e in range(lo,hi+1):\n'+bf[bf.index('                    q='):]
put('quota.py','''"""Integer enumeration within deadline and capacity limits, retaining the registered ties."""
import numpy as np
from numba import njit
import profile_x1 as px
from platform_x1 import CAP

'''+qt+bf)
pf=d/'platform_four.py'
put('platform_four.py',(lines(pf,1,6)+lines(pf,8,31)+lines(pf,41).split('if __name__')[0]).replace(',run_adapt','').replace('design.json','four.json'))
four=lines(fr,4,8)+'from quota import bounded_frontier\n'+lines(fr,11,15)+lines(fr,44,96)+lines(fr,111,128).split('    # Supply')[0]
four+='''
    def build(n,dl,t,analytic,el):
        return menu(n,dl,t,el,deadline_bounds,**(menu_options or {}))
    for c in cases:
        yield formal.solve_case(c,methods,build,mapping_policy=mapping_policy,
             recover_hot=recover_hot,search_rule=search_rule,prepare=setup,
             lower_bound=lower,assign=assignment,index=indices)
        plant.cache.clear()
'''
put('four.py',four)
ev=i/'evaluate.py'
put("evaluate.py",'''import platform_x1 as x
from platform_x1 import *
from scipy.optimize import milp, Bounds, LinearConstraint

def average(q):
    if len(q)==14:
        import four
        return four.average(q)
    return x.average(q)

'''+lines(ex/'experiment.py',29,47)+lines(ev,15,56).replace('    if not all(menus)', '''    if np.any(plant.ambient):
        rows=ordered(menus,plant,ini,seconds)
        return rows,{"admissible_pairs":len(rows)}
    if not all(menus)'''))
form=f/'formal.py'
s='"""Single Proposed search path. Platform callbacks supplied once per profile."""\n'+lines(form,3,9)+lines(form,12,15)+lines(form,23,60)+lines(form,68)
s=s.replace('recover_hot=False,search_rule=None):','''recover_hot=True,search_rule="MixedPrefix384",
               prepare=setup,lower_bound=None,assign=x.assignment,index=x.release_index):''')
s=s.replace('=setup(case)','=prepare(case)').replace(']=relax(case',']=(lower_bound or relax)(case')
s=s.replace('    j,H=workload(case','''    if case.get("ambient_C",35)!=35 and case["history_period"] is None:
        h["safe"]=h["entry_peak"]<=case.get("limit_C",80)-1e-7
    j,H=workload(case''')
s=s.replace('coords=[x.release_index(z)','coords=[index(z)').replace('q:x.assignment(js','q:assign(js')
s=s.replace('    for arm in methods:', '    assert methods==("Proposed",)\n    for arm in methods:')
s=s[:s.index('        if arm in ORDINARY')] + textwrap.indent(textwrap.dedent(s[s.index('            analytic=arm'):s.index('        if arm in ORDINARY',s.index('            analytic=arm'))]),'        ') + s[s.index('        elapsed=time.perf_counter()'):]
s=s.replace('if arm in ENHANCED else 24','').replace('if arm in ENHANCED:', 'if arm=="Proposed":')
s=s[:s.index('        source={"CAuWS')]+'        source=arm\n'+s[s.index('        direct=diversify'):]
s=s[:s.index('        if search_rule and not diversify:')]+s[s.index('        candidate_time=time.perf_counter()'):]
s=s[:s.index('    if "Reference-objective" in methods')]+s[s.index('    return rec\n\ndef relax') if '    return rec\n\ndef relax' in s else s.index('    return rec\n\n\ndef relax'):]
put("formal.py",s)
put('maps.py',lines(REF/'mapspace/search.py').replace('from mapping_diversity import policy','import policy'))
rp=REF/'synthesis/routing.py'
put('synthesis/__init__.py','"""Structural routing."""')
put('synthesis/routing.py','''import json
from functools import partial
from pathlib import Path
from maps import MapSearch
import policy
PROFILE=json.loads((Path(__file__).resolve().parents[1]/"profile.json").read_bytes())
'''+lines(rp,12,16)+lines(REF/'compact/search.py',27,66)+'''
def select(rule,inherited,menus,modes,counts):
    assert rule==PROFILE["map_rule"]
    return compact_policy(counts,frozen=True)
''')
mr=f/'multirank.py'
forward=lines(PREV/'variants/combo.py',13,33).replace(" counts_used['ordered_runs']+=1\n","").replace('pc()','perf_counter()').replace('forward_iter','iter_until')
forward="\n".join('    '*(len(z)-len(z.lstrip()))+z.strip() for z in forward.splitlines())
put('multirank.py',lines(mr).split('        # Shift each stage')[0]+'''
    def __iter__(self):
        return self.iter_until(math.inf)

'''+textwrap.indent(forward,'    ')+'\n\n'+lines(mr,89))
th=PREV/'variants/thermal.py'
cert='''"""One-pass infinity norm screen with recursive half-interval certificates."""
import numpy as np
import common as cm
from profile_x1 import obs
from numba import njit

'''+lines(px,93,100)+'''        h=dt/10000.
        hi=lo+.5*h*np.exp(h*np.linalg.norm(A,np.inf))*np.max(np.abs(A@z0[:8]+a))
'''+lines(px,103,112)
cert=cert.replace('matrices(','cm.matrices(')
ts=lines(th,3,23)+lines(th,32,53)
ts=ts[:ts.index('  if mode==1')] + ts[ts.index('  lo=-1e10'):]
ts=ts.replace('  if mode==2:\n   der=', '  der=').replace('   upper=max','  upper=max')
ts=ts[:ts.index('  if mode==1')]+ts[ts.index('  h=rows'):]
ts=ts.replace('  h=rows',' h=rows').replace('  step=(', ' step=(')
ts=ts.replace(' if mode==0:step=np.empty((1,1,1))\n','').replace('mode==2 and ','').replace('mode<2 or ','').replace(',mode)',')')
ts=ts.replace("  nf.__globals__['matrices']=x.px.matrices\n","").replace('q=nf(', 'q=eval_plan(').replace('x.cm.matrices','cm.matrices').replace('def diag_eval','def evaluate')
ts="\n".join('    '*(len(z)-len(z.lstrip()))+z.strip() for z in ts.splitlines())
put("certification.py",cert+ts)
entry=REF/'final_algorithm/algorithm.py'
rec=lines(entry)
rec=rec[rec.index('    profiles = set()'):rec.index('def solve(case,')]
rec=rec.replace('        sys.path.insert(0,str(PROJECT))\n        from mapping_diversity import policy','        import policy')
rec=rec.replace('None if frozen else policy','policy').replace('options=local_options(search_rule,x.CAP)','options=dict(capacities=tuple(PROFILE["capacities_ticks"]))')
put('entry.py','''"""One profile per isolated worker. The public interface lives in algorithm.py."""
from functools import partial
import four
from four import formal,x
from failure_certificate import explain
from capacity import witness
from synthesis.routing import PROFILE
OFFICIAL_RULE=PROFILE["map_rule"]

def records(cases):
    limits={c.get("limit_C",80) for c in cases}
    if len(limits)!=1:
        raise ValueError("A batch must share one temperature limit")
    x.cm.limit=float(limits.pop())
    for c in cases:
        if c.get("ambient_C",35)!=35 and (
            len(c["counts"])!=2 or len(c["counts"][0])!=2 or not c["plant"].endswith("-E0")):
            raise ValueError("Ambient sweeps use two-scene two-class E0 cases")
    methods=("Proposed",)
    recover_hot=True
    search_rule=OFFICIAL_RULE
'''+rec+'''
def solve_one(case):
    try:
        return delivery(next(records([case])))
    except RuntimeError as error:
        if "infeasible" not in str(error).lower():
            raise
        proof=witness(case,x.px.dur)
        if proof is None:
            raise
        return dict(case=case,status="proven_infeasible",diagnosis=proof,winner=None,plan=None,certificate=None)
''')
dump(OUT/"build_sources.json",src)
print("static engine built from",len(src),"sources")
