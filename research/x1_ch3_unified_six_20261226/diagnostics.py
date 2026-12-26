"""Independent scalar cross-checks and a transparent ledger of every miss."""
from pathlib import Path
import sys,csv,statistics,collections,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tabulate_six import T,read,write,mean,ours,lit,ab,layout,main,src,seq,heat,nam,cases
from archive_six import stream,P,os
a={(r['tag'],r['arm']):r for r in read('calls')}
i={r['tag']:r for r in read('inputs')}
def ok(t,m):return a[t,m]['status']=='ok'
def num(t,m,f):return float(a[t,m][f])
def assertv(x,y):
 if y=='':assert x=='',x
 else:assert math.isclose(float(x),float(y),rel_tol=1.e-11,abs_tol=1.e-11),(x,y)
assert len(a)==12742 and len(i)==1946 and set(main|seq|heat)==set(i)
for (t,m),r in a.items():
 assert (r['J']!='')==ok(t,m) and (not ok(t,m)or 0<float(r['J']) and float(r['upper_C'])<=cases[t]['limit_C'])
 assert (t in src and m in lit+['NoPrefix'])==(r['source']!='new')
assert sum(ok(t,ours)for t in main)==sum(r['Unified_status']=='ok' for r in read('paired'))
assert all(not ok(t,'NoDP')or ok(t,ours)and num(t,ours,'J')<=num(t,'NoDP','J')+1.e-9 for t in main)
# The same base number is reused across levels. Cell means are never added together.
G=collections.defaultdict(list)
for r in layout:G[nam(r)].append(r['tag'])
assert len(G)==47 and all(len(v)==len(set(v))==50 for v in G.values())
metrics=[]
for group,tags,ms in [('E'+str(e),sorted({r['tag']for r in layout if r['experiment']==e}),lit)for e in (1,2,3)]+[
   ('main',sorted(main),lit),('scene_joint',sorted({r['tag']for r in layout if r['experiment']==3}),[ours,'Sequential']),
   ('order',sorted({r['tag']for r in layout if r['experiment']==4}),[ours,'Sequential']),
   ('heat',sorted(heat),[ours,'Reference']),('ablation',sorted(main),ab)]:
 common=[t for t in tags if all(ok(t,m)for m in ms)]
 for m in ms:
  good=[t for t in tags if ok(t,m)];pair=[t for t in good if ok(t,ours)]
  metrics.append(dict(group=group,arm=m,n=len(tags),solved=len(good),common=len(common),
      pct=100*len(good)/len(tags),J=mean(num(t,m,'J')for t in common),
      cpu_s=mean(num(t,m,'cpu_s')for t in tags),n_paired=len(pair),
      pair_saved=mean(100*(1-num(t,ours,'J')/num(t,m,'J'))for t in pair)))
write('overview',metrics)
for table,ms in [('exp1_load',lit),('exp2_deadline',lit),('exp3_scale',lit),('exp4_seq',[ours,'Sequential']),
                 ('exp5_heat',[ours,'Reference']),('exp6_levels',ab),('main',lit),('exp6_mechanisms',ab)]:
 for r in read(table):
  g=r['group'];m=r['arm']
  ts=G[g] if g in G else sorted(main if g=='primary1400' else set(src) if g=='reused250' else
         main-set(src) if g=='additional1150' else {t for t in main if len(cases[t]['counts'][0])==int(g[-1])})
  common=[t for t in ts if all(ok(t,l)for l in ms)]
  pair=[t for t in ts if ok(t,m)and ok(t,ours)]
  assert int(r['solved'])==sum(ok(t,m)for t in ts)==int(r['paired'])+int(r['other_only'])
  assert int(r['n'])==len(ts)and int(r['common_n'])==len(common)and int(r['paired'])==len(pair)
  assertv(r['cpu_s'],sum(num(t,m,'cpu_s')for t in ts)/len(ts))
  assertv(r['common_J'],mean(num(t,m,'J')for t in common))
  assertv(r['pair_saved_pct'],mean(100*(num(t,m,'J')-num(t,ours,'J'))/num(t,m,'J')for t in pair))
  assert int(r['win'])+int(r['loss'])+int(r['tie'])==len(pair)
detail=[];stages=[]
for t,obs in stream(Path(os.environ.get('S_RAW',P/'raw'))):
 if t in seq:
  r=obs['Sequential']['row']
  stages.append(dict(tag=t,scenes=len(cases[t]['counts']),Unified=a[t,ours]['status'],Sequential=r['status'],
        unified_tests=a[t,ours]['checks'],unified_paths=a[t,ours]['paths'],prefix_tests=r.get('prefix_tests',0),
        local_ranks=' '.join(map(str,r.get('ranks',[]))),boost_scene=r.get('boost_at',''),failed_scene=r.get('failed_scene','')))
 if t not in main or ok(t,ours):continue
 c=cases[t];u=a[t,ours]
 detail.append(dict(tag=t,classes=len(c['counts'][0]),rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],
    scenes=len(c['counts']),classification=i[t]['classification'],proof=i[t]['proof'],stage=u['status'],
    checks=u['checks'],prefix=u['prefix_calls'],replay=u['replay'],accepted=u['paths'],
    solved_by='|'.join(m for m in lit[1:]+ab[1:]+['Sequential','Reference'] if (t,m) in a and ok(t,m))))
write('unsolved',sorted(detail,key=lambda r:r['tag']))
write('exp4_ranks',sorted(stages,key=lambda r:r['tag']))
diagnoses=[]
for g,ts in [('main',sorted(main))]+[(g,G[g])for g in G if g[:2]in ('E1','E2','E3')]:
 s=collections.Counter(i[t]['classification']for t in ts)
 solved=sum(ok(t,ours)for t in ts);known=s['feasible']+s['prior_witness']
 diagnoses.append(dict(group=g,n=len(ts),solved=solved,known_feasible=known,miss=known-solved,proven_infeasible=s['infeasible'],
       unknown=s['unknown'],coverage_pct=100*solved/known if known else '',all5=sum(all(ok(t,m)for m in lit)for t in ts),
       prefix_run=sum(int(a[t,ours]['prefix_calls'])>0 for t in ts),prefix_supplied=sum(int(a[t,ours]['prefix_kept'])>0 for t in ts),
       boost=sum(int(a[t,ours]['replay'])for t in ts),boost_won=sum(int(a[t,ours]['recovered'])for t in ts)))
 assert known+s['infeasible']+s['unknown']==len(ts)
write('evidence',diagnoses)
print('PASS',len(G),'points,',len(detail),'misses or failures,',len(stages),'sequential comparisons')
print('main coverage',diagnoses[0])
