"""Independent time/resource, energy and thermal verification. No solver imports."""
import sys,os,hashlib,csv,json,collections,lzma,gzip
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['SIX_U']]
from archive_six import matrix,main,src,stream,plan,load,cases,U,P,S,previous,LIT,heat,seq,index
from protocol_menu import d
from verify5 import base,rv,ga,summary,v,np
from functools import lru_cache
assert 'unified' not in sys.modules and 'standalone'not in sys.modules and 'cauws' not in sys.modules
v.cases.update(cases)
T=Path(os.environ.get('S_TABLES',P/'tables'))
T.mkdir(parents=True,exist_ok=True)
def history(k,c):
 period=c['history_period'] or None
 if period:return base.a.history(k,period,c['entry_clock'],c['limit_C'])
 cl,ini=rv.initial(*k[:2],None,c['entry_clock'])
 hi=35+max(ini[rv.OBS])
 assert hi<c['limit_C']
 return hi,hi,hi,cl,ini
def tracetemps(t,method,k,j,p,H,cl,ini):
 dt,codes,_=rv.ledger(j,p,H,cl,k)
 now=0;state=np.r_[ini,1.,0.];nxt=0
 for step,code in zip(dt,codes):
  dur=int(step);a=int(code)
  while nxt<=now+dur:
   z=state if nxt==now else rv.transition(k,a,nxt-now)[0]@state
   yield dict(tag=t,arm=method,ms=nxt/10,hot_C=max(z[rv.OBS])+35,gpu_C=z[1]+35,npu_C=z[2]+35,J=z[9])
   nxt+=100
  state=rv.transition(k,a,dur)[0]@state
  now+=dur
 assert now==H
def audit(t,records):
 c=cases[t];k=(c['plant'],c['ambient_C'],c.get('profile'));j,H=rv.calendar(c);cap=c['limit_C']
 pk0,up0,inlet,cl,ini=history(k,c)
 assert up0<=cap
 jobs=rv.digest(j);cache={};rows=[];tr=[];proofs=set()
 def verify(h,p,z,a):
  x=np.asarray(p)
  assert rv.digest(x)==h and hashlib.sha256((x[:,0]>=8).tobytes()).hexdigest()==z['mapping']
  if (t,h) not in cache:
   dt,codes,sw=rv.ledger(j,x,H,cl,k)
   J,pk,up,ref,splits=rv.integrate(k,dt,codes,ini,cap if z['safe'] else 1000)
   if not z['safe'] and pk<=cap:
    try:rv.integrate(k,dt,codes,ini,cap)
    except ValueError as exc:assert str(exc) in ('temperature above limit','uncertified temperature')
    else:raise AssertionError(('rejection',t,h))
   cache[t,h]=dict(tag=t,plan=h,valid=int(z['safe']),J=J,ref_J=ref,peak_C=pk,upper_C=up if z['safe']else '',
          switches=sw,splits=splits if z['safe']else '',error_J=0.,methods=set())
  x=cache[t,h]
  x['methods'].add(a);x['error_J']=max(x['error_J'],abs(x['J']-z['J']))
  assert x['error_J']<1e-6 and abs(x['ref_J']-z['ref'])<1e-6 and x['switches']==z['sw']
  assert bool(x['valid'])==bool(z['safe'])
  if z['safe']:
   assert not z['unc'] and max(x['upper_C'],z['upper'])<=cap
   assert max(abs(x['peak_C']-z['peak']),abs(x['upper_C']-z['upper']))<1e-6
 for a,o in sorted(records.items()):
  r=o.get('row',o)
  assert r['jobs']==jobs and 0<float(r['cpu'])<600 and 0<float(r['wall'])<600
  aj='Yao-GE'if a=='GE'else a
  row=dict(tag=t,arm=aj,source=o.get('source','new'),status=r['status'],cpu_s=float(r['cpu']),wall_s=float(r['wall']),
           J='',upper_C='',peak_C='',winner='',checks='',paths='',cert_count='',unsafe='',unconstrained_hot='',
           init_J='',first_J='',replay='',recovered='',prefix_calls='',prefix_kept='',milp_limits='',setting_limits='',milp_calls='',prefix_tests='',boost_at='')
  if o.get('source')=='archive_C':
   for name in ('J','upper_C','milp_limits','setting_limits'):row[name]=r[name]
   assert bool(r['J'])==(r['status']=='ok') and (not r['J'] or float(r['upper_C'])<=cap)
   rows.append(row);continue
  assert abs(r['inlet']-inlet)<1e-6
  w=r['winner'];cert=o['cert'];plans=o['plans']
  if a in LIT:
   proof,win=base.check(t,o,cache)
   if proof:proofs.add(proof)
   if a=='CAuWS':
    row['milp_limits']=sum(q['stats'].get('limits',0)for q in o['attempts'])
    row['milp_calls']=sum(q['stats'].get('milp_calls',0)for q in o['attempts'])
    row['setting_limits']=sum(q.get('why')=='search wall-clock limit'for q in o['attempts'])
   if a=='GE'and not proof:
    pop=ga.random_pop(ga.key(t,0),len(j));before=ga.digest(pop)
    p=ga.earliest(t)
    if p is not None:pop[0]=p[:,0]
    seen=ga.check_ga(t,0,a,o,before,ga.digest(pop),cache)
    assert win==bool(seen)
  else:
   assert abs(r['past']-pk0)<1e-6 and 0<=r['checks']<=384 and len(r['initial'])<=4
   assert len(r['after'])==(0 if a=='NoDP'else len(r['initial']))
   assert len(set(cert[h]['mapping']for h in r['initial']))==len(r['initial'])
   assert set(r['initial']+r['after'])==set(plans)==set(cert)
   assert all(cert[h]['mapping']==cert[y]['mapping']for h,y in zip(r['initial'],r['after']))
   if 'proof'in r:proofs.add(base.a.check_demand(r['proof'],c,k,j))
   for h in cert:verify(h,plans[h],cert[h],a)
   retry=r.get('replay',{})
   if a=='NoReplay':assert not retry
   if a=='Sequential':assert len(r['initial'])<=1 and r.get('prefix_tests',0)<=8*len(c['counts'])+1
   if retry:
    assert retry['raised']==sum(m not in (7,11)for m in retry['source'])
    if retry['passed']:
     assert len(r['initial'])==1 and [p[0]for p in plans[r['initial'][0]]]==[7 if m<8 else 11 for m in retry['source']]
   initial=[cert[h]['J']for h in r['initial'] if cert[h]['safe']]
   first=[cert[h]['J']for h in r['initial'][:1]+r['after'][:1] if cert[h]['safe']]
   row.update(init_J=min(initial,default=''),first_J=min(first,default=''),checks=r['checks'],paths=len(r['initial']),
              prefix_calls=len(r.get('prefix',[])),prefix_kept=sum(len(i['kept'])for i in r.get('prefix',[])),
              replay=int(bool(retry.get('raised'))),recovered=int(bool(retry.get('passed') and w)),
              prefix_tests=r.get('prefix_tests',''),boost_at=r.get('boost_at',''))
   if t in heat and t.endswith('_01') and a in ('Unified','Reference') and w:
    x=list(tracetemps(t,a,k,j,np.array(plans[w]),H,cl,ini))
    assert abs(x[-1]['J']-cert[w]['J'])<1e-6
    tr.extend(x)
  assert w==min((h for h,z in cert.items() if z['safe']),key=lambda h:(cert[h]['J'],h),default=None)
  assert bool(w)==(r['status']=='ok')
  row.update(winner=w or '',cert_count=len(cert),unsafe=sum(not z['safe']for z in cert.values()),
      unconstrained_hot=int(not min(cert.values(),key=lambda z:z['J'])['safe'])if cert else '')
  if w:row.update(J=cert[w]['J'],upper_C=cert[w]['upper'],peak_C=cert[w]['peak'])
  rows.append(row)
 u=records.get('Unified')
 if u and 'NoDP'in records:
  nd=records['NoDP']
  assert nd['row']['initial']==u['row']['initial'] and not nd['row']['after']
  assert nd['row']['checks']==u['row']['checks']
  for h,z in nd['cert'].items():assert z==u['cert'][h]
 if u and 'NoPrefix'in records and not u['row'].get('prefix'):
  assert records['NoPrefix']['cert']==u['cert'] and records['NoPrefix']['row']['winner']==u['row']['winner']
 if u and 'NoReplay'in records and 'replay' not in u['row']:
  assert records['NoReplay']['cert']==u['cert']
 if u and 'Reference'in records:
  assert u['row']['menu']==records['Reference']['row']['menu']
 solved=any(r['status']=='ok'for r in rows)
 relax=summary.relaxed(c)[0]if len(c['counts'][0])==2 else ''
 if relax==0:proofs.add('relaxed')
 assert not(solved and proofs),(t,proofs)
 evidence=dict(tag=t,input_key=matrix.key(c),jobs=jobs,requests=len(j),horizon_ticks=H,history_peak_C=pk0,
   history_upper_C=up0,inlet_C=inlet,limit_C=cap,ambient_C=c['ambient_C'],period_ms=c['history_period']/10,
   proof='|'.join(sorted(proofs)),classification='feasible' if solved else 'infeasible' if proofs else 'unknown',
   plans=len(cache),max_J_error=max([z['error_J']for z in cache.values()]+[0.]))
 return rows,evidence,tr
def run():
 old=previous();results=[];evidence=[];tr=[]
 test=sys.argv[1] if len(sys.argv)>1 else None
 if test=='--smoke':
  # Check all roles without waiting for the longest four-way jobs.
  tags=[t for t in sorted(cases) if all(p.exists() for a,p in plan(t))]
  tags=sorted(set([t for t in tags if t in heat][:5]+[t for t in sorted(heat) if t.endswith('_01')]+list(src)[:3]))
  iterable=[(t,load(t) if t not in src or all(p.exists()for a,p in plan(t))else {})for t in tags]
  iterable+=[(t,load(t,LIT))for t in sorted(main-set(src)) if all(p.is_file()for a,p in plan(t) if a in LIT)][:4]
 elif test=='--heat':iterable=((t,load(t))for t in sorted(heat))
 elif test=='--ours':iterable=((t,load(t,set(['Unified','NoDP','NoPrefix','NoReplay','Reference','Sequential'])))for t in sorted(cases))
 else:iterable=stream(Path(os.environ.get('S_RAW',P/'raw')))
 for n,(t,q)in enumerate(iterable,1):
  assert not (set(old.get(t,{}))&set(q))
  try:r,e,z=audit(t,q|old.get(t,{}))
  except Exception:
   print('ERROR',t,flush=True);raise
  results+=r;evidence.append(e);tr+=z
  if n%100==0:print(n,len(results),flush=True)
 if test=='--smoke':print('PASS',n,len(results));return
 if not test:
  assert len(results)==12742 and len(evidence)==1946
  assert len({r['input_key']for r in evidence})==1946
  assert sum(r['source']=='new'for r in results)==11242
  assert len({(r['tag'],r['arm'])for r in results})==len(results)
  extra=index(U/'tables/feasibility.csv')
  for t in src:
   if extra[t]['classification']=='feasible':
    row=next(z for z in evidence if z['tag']==t)
    assert row['classification']!='infeasible'
    if row['classification']=='unknown':row['classification']='prior_witness'
 for f,rs in [('calls.csv',results),('inputs.csv',evidence),('thermal_trace.csv',tr)]:
  matrix.write(T/f,sorted(rs,key=lambda r:(r['tag'],r.get('arm',''),r.get('ms',0))))
 print('PASS',len(results),len(evidence),len(tr),sum(r['plans']for r in evidence),max(r['max_J_error']for r in evidence))
if __name__=='__main__':run()
