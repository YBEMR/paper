"""Independent validation of all scheduling outputs, including secondary trials."""
from pathlib import Path
import sys,time,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import d,v,P,cases,kdim,orders,number,jobs
from bundle import parts,read
import verify5 as auditor
assert not {'solver','standalone','factorial','yao','joiner','cauws'}.intersection(sys.modules)
# verify5.audit takes case data from the independent checker in audit_lit.
auditor.kdim=kdim
auditor.jobs=lambda t:[(n,p if n=="Bridge" else r)for n,r,p in jobs(t)]
v.cases.update(cases)
assert auditor.base.v is v
def run(watch):
    pending=dict(parts())
    cache={}
    check={}
    while pending:
        ready=[p for p in pending if p.is_file()]
        if not ready:
            if not watch:raise ValueError(list(pending))
            time.sleep(9)
        for p in ready:
            for t,b in read(p,pending.pop(p)):
                assert t not in check
                z=auditor.audit(t,b,cache)
                runs=[auditor.normalize(a)for a in b['runs']]
                assert len({a['jobs'] for a in runs})==1
                main=runs[:5]
                assert all(a['trial']==a['repeat']==0 for a in main)
                z.update(base_pair=str(kdim(t))+'-'+str(number(t)).zfill(2),
                    main_solvers=sum(bool(a['winner'])for a in main),
                    supplementary_only=int(z['classification']=='feasible'and not any(a['winner']for a in main)))
                check[t]=z
            print('verified',p.name,len(check),len(cache),flush=True)
    assert set(check)==set(cases)==set(orders)
    print('PASS',len(check),len(cache),max(x['error_J']for x in cache.values()),
          collections.Counter(a['classification'] for a in check.values()))
    for a in cache.values():a['methods']='|'.join(sorted(a['methods']))
    v.write('certificates.csv.xz',[cache[k] for k in sorted(cache)])
    v.write('feasibility.csv',[check[t]for t in sorted(check)])
if __name__=='__main__':run('--watch'in sys.argv)
