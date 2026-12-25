"""Serial ablation. Two task dimensions in isolated processes. No official source is edited."""
from pathlib import Path
import sys, os, hashlib, json, gzip, time, collections
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
X=Path(os.environ['X']).resolve()
OUT=Path(os.environ['OUT']).resolve()
sys.path[:0]=[str(X/'localstudy/src'),str(ROOT)]
import standalone as st
from standalone import x, np, e, local, formal, routing
import mechanisms as m
from capacity import witness
from failure_certificate import explain
import scipy, numba, llvmlite
assert [lib.__version__ for lib in (np,scipy,numba,llvmlite)]==['1.26.4','1.13.1','0.61.2','0.44.0']
assert Path(st.__file__).resolve()==X/'localstudy/src/standalone.py'
assert Path(formal.__file__).resolve()==X/'pilot/algorithm/engine/formal.py'
for line in (ROOT/'DESIGN.sha256').read_text().splitlines():
    h,p=line.split()
    assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h
C=json.loads((ROOT/'cases.json').read_bytes())
TIMED=set(json.loads((ROOT/'timed.json').read_bytes()))
ARMS=['Base','A','B','C','D']
ledger,evaluate,validate=x.cm.ledger,x.cm.evaluate,x.cm.validate
buckets,selected=local.buckets,local.selected

@lru_cache(None)
def narrow(count,dl,tail,analytic,electrical):
    return m.tightened(count,dl,tail)


class CaseMemo:
    """Only valid for one complete input and its identical physical model.
    The timed run uses no memoization across arms. History is always evaluated
    separately. The trace hook for D is armed only once the search starts.
    """
    def __init__(self,batch):
        self.batch=batch
        self.L={}
        self.V={}
        self.Z={}
        self.valid=set()
    def enable(self,arm):
        self.active=False
        self.collect=(arm=='D')
        self.traces={}
        x.cm.ledger=self.build if self.batch or self.collect else ledger
        x.cm.evaluate=self.eval if self.batch or self.collect else evaluate
        x.cm.validate=self.check if self.batch else validate
        x.retime=self.refine if self.batch else st.compact
    def check(self,j,p,H,entry):
        if not self.active:return validate(j,p,H,entry)
        k=p.tobytes()
        if k not in self.valid:
            validate(j,p,H,entry)
            self.valid.add(k)
    def build(self,j,p,H,entry):
        if not self.active:return ledger(j,p,H,entry)
        self.plan=id(p)
        if not self.batch:return ledger(j,p,H,entry)
        k=p.tobytes()
        if k not in self.L:self.L[k]=ledger(j,p,H,entry)
        return self.L[k]
    def eval(self,model,L,ini):
        if not self.active:return evaluate(model,L,ini)
        if self.batch:
            k=id(L)
            if k not in self.V:self.V[k]=evaluate(model,L,ini)
            v,tr=self.V[k]
        else:v,tr=evaluate(model,L,ini)
        if self.collect:self.traces[self.plan]=(L[0],tr)
        return v,tr
    def refine(self,j,p,H,entry,L,tr):
        k=p.tobytes()
        if k not in self.Z:self.Z[k]=st.compact(j,p,H,entry,L,tr)
        return self.Z[k]
    def disable(self):
        self.active=False
        x.cm.ledger,x.cm.evaluate,x.cm.validate,x.retime=ledger,evaluate,validate,st.compact
        local.buckets,local.selected=buckets,selected
        routing.select=st.select


def serialize(r,arm,elapsed,counts):
    c=r['case']
    s=r['methods'].get('Proposed',{}).copy()
    s.pop('first_safe_clock',None)
    w=s.get('winner')
    cert=r['certificates']
    p=r['plans'].get(w)
    assert not s.get('timeout')
    assert len(cert)<=24 and s.get('screen_attempts',0)<=384 and len(s.get('joint_results',[]))<=4
    assert s.get('screened',0)<=128 and s.get('attempts',0)<=20
    assert w==min((a for a,v in cert.items() if v['safe']),key=lambda a:(cert[a]['J'],a),default=None)
    if w:assert x.schedule_hash(p)==w
    proof={}
    status='safe' if w else 'no_safe_schedule_found'
    if not r['history']['safe']:
        assert w is None
        status='invalid_history'
    elif not w:
        proof=witness(c,x.px.dur) or explain(r['jobs'],x.px.dur)
        if 'scene' in proof or proof.get('status')=='proven_infeasible':status='proven_infeasible'
    return dict(arm=arm,status=status,wall_s=elapsed,search=s,certs=cert,winner=w,plan=p,
                jobs_hash=r['jobs_hash'],history=r['history'],entry=r['entry'],initial=r['initial_rise_K'],
                proof=proof,scan=counts)


def execute(c,methods,builder,opts,arm,memo,warm):
    memo.enable(arm)
    tight=arm in ('A','C','D')
    counts=collections.Counter()
    def route(*args):
        original,meta=st.select(*args)
        memo.active=True
        if arm in ('B','C','D'):
            return m.Boundary(memo.traces if arm=='D' else None,warm),dict(meta,route=arm)
        return original,meta
    routing.select=route
    if memo.batch:
        # Instrument each distinct one-second template once per menu rule.
        # On a cache hit, retrieve the previously measured scan counts.
        def count_bins(*args):
            rows=buckets(*args)
            counts['quota']+=int(rows[2].sum())
            counts['prefixes']+=int(rows[3])
            return rows
        def count_choices(*args):
            chosen=selected(*args)
            counts['recipes']+=4*len(chosen)
            return chosen
        local.buckets,local.selected=count_bins,count_choices
        def menu(n,dl,tail,analytic,electrical):
            key=(tight,n,dl,tail,analytic,electrical)
            if key not in templates:
                counts.clear()
                choices=(narrow if tight else st.menu)(n,dl,tail,analytic,electrical)
                templates[key]=choices,dict(counts)
            if key not in seen:
                total.update(templates[key][1]);seen.add(key)
            return templates[key][0]
        total=collections.Counter()
        seen=set()
    else:
        st.menu.cache_clear()
        narrow.cache_clear()
        menu=narrow if tight else st.menu
        if 'prepare' in opts:
            # Four-class entry physics is normally shared within a process.
            # Flush both matrix caches before every timed solve.
            plant=opts['prepare'](c)[0]
            plant.cache.clear()
            plant.eig.clear()
    try:
        if MODE=='time':cpu_start=time.process_time()
        start=time.perf_counter()
        try:
            if not memo.batch and not tight:r=st.solve(c,methods,builder,**opts)
            else:r=st.original(c,methods,menu,**dict(opts,assign=local.modes))
        except RuntimeError as err:
            if 'infeasible' not in str(err).lower() or not witness(c,x.px.dur):raise
            _,cl,ini,h,j,H=opts.get('prepare',formal.setup)(c)
            r=dict(case=c,entry=cl,initial_rise_K=ini,history=h,jobs=j,jobs_hash=x.schedule_hash(j),H_ticks=H,methods={},certificates={},plans={})
        elapsed=time.perf_counter()-start
        if MODE=='time':cpu_elapsed=time.process_time()-cpu_start
    finally:
        memo.disable()
    row=serialize(r,arm,elapsed,dict(total) if memo.batch else {})
    if MODE=='time':row['cpu_s']=cpu_elapsed
    return r,row


def wrapped(c,methods,builder,**opts):
    t=c['id']
    warm=t=='warm'
    memo=CaseMemo(MODE=='batch' and not warm)
    order=0 if warm or MODE=='batch' else order_index[t]%len(ARMS)
    group={}
    for arm in ARMS[order:]+ARMS[:order]:
        result,row=execute(c,methods,builder,opts,arm,memo,warm)
        group[arm]=row
        if arm=='Base':main=result
    assert len({z['jobs_hash'] for z in group.values()})==1
    for names in [('Base','B'),('A','C','D')]:
        assert len({group[a]['search'].get('local_hash') for a in names})==1
    def seeds(a):
        return [v['id'] for v in group[a]['search'].get('events',[]) if v['stage']=='construct']
    assert seeds('C')==seeds('D')
    if warm:
        templates.clear();st.menu.cache_clear();narrow.cache_clear()
    else:
        # Store each plan once per input, with its full certificate per arm.
        plans={}
        for a,z in group.items():
            p=z.pop('plan')
            if p is not None:plans[z['winner']]=p
        out=dict(tag=t,runs=group,plans=plans)
        target=folder/(t+'.gz')
        tmp=target.with_suffix('.part')
        tmp.write_bytes(gzip.compress(json.dumps(out,default=x.cm.serial,separators=(',',':'),allow_nan=False).encode(),compresslevel=2,mtime=0))
        tmp.replace(target)
    print(t,' '.join(f"{a}:{z['certs'][z['winner']]['J']:.7f}" if z['winner'] else a+':'+z['status'][:3] for a,z in group.items()),
          's',round(sum(z['wall_s'] for z in group.values()),3),flush=True)
    return main


if __name__=='__main__':
    MODE,K,*subset=sys.argv[1:]
    K=int(K)
    assert MODE in ('batch','time','test') and K in (2,4)
    folder=OUT/MODE
    folder.mkdir(exist_ok=True,parents=True)
    tags=[t for t in sorted(C) if len(C[t]['counts'][0])==K and (MODE!='time' or t in TIMED)]
    order_index={t:i for i,t in enumerate(tags)}
    if subset:
        assert set(subset)<=set(tags);tags=subset
    tags=[t for t in tags if not (folder/(t+'.gz')).exists()]
    if not tags:sys.exit(0)
    # Old and new pairs are kept separate. Visit the known diagnostic cases first.
    if MODE=='batch':
        first=['D2_19_07','D2_19_11','D2_19_21','S7_06','S8_06']
        tags=sorted(tags,key=lambda t:(t not in first,t not in TIMED,t))
    templates={}
    formal.solve_case=wrapped
    warm=dict(C[f'L{K}_120_01'],id='warm')
    cases=[warm]+[C[t] for t in tags]
    if K==4:
        for result in e.records(cases):pass
    else:
        for c in cases:next(e.records([c]))
