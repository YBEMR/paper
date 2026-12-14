def regtest(tags,variant):
 for t in tags:
  r=fr[t]
  c=case(t)
  reset_menu()
  with globals_for_solve(), (ppatch(variant) if variant=='RefCredit' else tpatch(variant)):
   rec=next(algorithm.records([c]))
   v=algorithm.delivery(rec);s=v['search'] or {}
   orig=getfile(rrs[t]['source'])
   assert v['jobs_hash']==r['jobs_hash']==orig['jobs_hash']
   assert (orig['winner'] or '')==r['winner'] and orig['status']==r['status']
   assert s.get('screen_attempts',s.get('attempts',0))<=384
   k=v['winner'] or '';a=(v['certificate'] or {}).get('J')
   d=(100*(a/float(r['J'])-1)) if a and r['J'] else None
   picks=s.get('seeds_for_joint',[]) or []
   oldpick=orig.get('picks',[]) or []
   msg('REG',json.dumps(dict(arm=variant,tag=t,group=r['panel'],ref=r['status'],test=v['status'],ref_J=float(r['J']) if r['J'] else None,J=a,change=d,ref_hash=r['winner'],winner=k,upper=(v['certificate'] or {}).get('upper'),picks_eq=set(picks)==set(oldpick),trials=s.get('screen_attempts',s.get('attempts',0)),n=len(picks)),separators=(',',':')))
