"""Audit from archive. Run in a fresh process without importing the scheduler."""
import sys,json,gzip,time,tempfile,math
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study_io import P,FR,b,grid,groups,records,order,stable,ROUNDS
import audit as audit
from audit import rv,np
import summary

def reference(t,c,prev,sw,wit):
    # These plans are read only after both methods have finished.
    witness=wit.get(t)
    if witness:
        assert prev['resolution']=='witness_only' and not sw
        choices=[(witness['plan'],witness['J'],witness['hash'])]
    elif sw:
        assert prev['resolution']=='swap'
        choices=[(sw[x],sw[x+'_J'],None) for x in ['initial','after']]
    else:
        assert prev['resolution'] in ('Guard','infeasible_relaxed')
        return prev['winner'],None,None
    key=(c['plant'],c['ambient_C'],None)
    j,H=rv.calendar(c)
    _,_,_,cl,ini=audit.history(key,c['history_period'],c['entry_clock'],80)
    accepted=[]
    for data,energy,h in choices:
        p=np.array(data)
        assert h is None or rv.digest(p)==h
        dt,codes,_=rv.ledger(j,p,H,cl,key)
        J,pk,upper,_,_=rv.integrate(key,dt,codes,ini,80)
        assert upper<=80 and abs(J-energy)<1e-6
        accepted.append((J,rv.digest(p),upper))
    J,h,upper=min(accepted)
    assert abs(J-float(prev['other_J']))<1e-6 and abs(upper-float(prev['other_upper']))<1e-6
    return h,J,upper

def verify(tmp):
    audit.cases.update(grid)
    prior={v['tag']:v for v in b.read_csv(FR/'tables/mesh.csv')}
    wit={v['tag']:v for v in records(FR/'tables/mesh_witnesses.jsonl.xz')}
    assert len(prior)==2401 and len(wit)==21
    cache={}; rows=[]
    for dest,source,tags in groups():
        if '--watch' in sys.argv:
            end=time.monotonic()+900
            while not dest.is_file():
                assert time.monotonic()<end,dest
                time.sleep(2)
        for t,rec,old in zip(tags,records(dest),records(source),strict=True):
            assert t==old['tag']==rec['tag'] and rec['limit']==80
            c=grid[t]; prev=prior[t]
            g=rec['arms']['Guard']; a=rec['arms']['Bridge']
            assert stable(g)==stable(old['arms']['Guard']),(t,'baseline drift')
            assert g['status']==prev['guard'] and (g['winner'] or '')==prev['winner']
            if g['status']!='timing':
                assert stable(g)==stable(a)
                assert rec['plans']==old['plans'] and rec['cert']==old['cert']
            else:
                assert not old['plans'] and not old['cert'] and not g['winner']
                assert len(a['join']['tried'])<=5 and len(a['initial'])<=1
                assert a['checks']==g['checks']+len(a['join']['tried'])
                assert a['first_checks']==g['checks'] and a['local']==g['local']
                assert a['menu_hash']==g['menu_hash']
            assert len(rec['times'])==ROUNDS
            for i,row in enumerate(rec['times']):
                assert list(row)==list(order(t,i))
                for arm,v in row.items():
                    assert 0<v['cpu'] and 0<v['wall']<600 and math.isfinite(v['cpu'])
                    assert 0<=v['extra_ns']<v['cpu']*1e9
                    assert (v['extra_ns']>0)==(arm=='Bridge' and g['status']=='timing')
                    if not i:
                        assert all(rec['arms'][arm].get(f,0)==n for f,n in v.items())
            assert set(rec['cert'])==set(rec['plans'])==set(a['initial']+a['after'])
            assert len(a['initial'])==len(a['after'])<=4 and a['checks']<=384
            for k,v in zip(a['initial'],a['after']):
                assert rec['cert'][k]['mapping']==rec['cert'][v]['mapping']
            tmp.write_bytes(gzip.compress(json.dumps(rec).encode(),compresslevel=1,mtime=0))
            audit.check(tmp,cache)
            w=a['winner']
            good=[h for h,v in rec['cert'].items() if v['safe']]
            assert w==min(good,key=lambda h:(rec['cert'][h]['J'],h),default=None)
            assert bool(w)==(a['status']=='ok')
            z=cache[t,80,w] if w else {}
            if w:
                assert z['valid'] and max(z['history_upper'],z['upper'])<=80
            lo,step=summary.relaxed(c)
            assert lo==int(prev['relaxed']) and (lo or not w)
            ref,other,upper=reference(t,c,prev,old['swap'],wit)
            if g['winner']:
                assert w==ref and abs(float(prev['guard_J'])-z['J'])<1e-6
            count1,count2=[n[0] for n in c['counts']]
            rows.append(dict(tag=t,first_count=count1,second_count=count2,old_source=prev['resolution'],
                 relaxed=lo,relaxed_last_step=step,guard=g['status'],bridge=a['status'],
                 outcome='feasible' if w else ('unknown' if lo else 'infeasible_relaxed'),
                 guard_checks=g['checks'],bridge_checks=a['checks'],
                 extra_checks=a['checks']-g['checks'],guard_paths=len(g['after']),
                 bridge_paths=len(a['after']),operation=a.get('join',{}).get('chosen'),
                 winner=w,reference=ref,same_hash=int(ref==w) if ref and w else None,
                 J=z.get('J'),upper_C=z.get('upper'),peak_C=z.get('peak'),
                 reference_J=other if other else prev['guard_J'],reference_upper_C=upper,
                 delta_J=z['J']-other if w and other else (0 if w and ref==w else None)))
        print('audited',dest.name,len(cache),Counter(v['outcome'] for v in rows),flush=True)
    assert len(rows)==len({v['tag'] for v in rows})==2401
    assert set(wit)=={v['tag'] for v in rows if v['old_source']=='witness_only'}
    b.write('grid.csv',rows)
    b.write('certificates.csv.xz',[cache[k] for k in sorted(cache)])
    print('max error J',max(v['error_J'] for v in cache.values()))
    print(Counter((r['old_source'],r['bridge'],r['operation'],r['same_hash']) for r in rows))

if __name__=='__main__':
    assert 'method' not in sys.modules and 'solver' not in sys.modules
    b.D.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=b.D) as temp:
        verify(Path(temp)/'one.gz')
