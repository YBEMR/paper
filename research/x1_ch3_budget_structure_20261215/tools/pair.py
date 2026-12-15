"""Equivalence test of the narrow U implementation (pair scoring only). No DP, no new J."""
from pathlib import Path
import sys,subprocess,types,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *
def batches():
    db=cases();groups=collections.defaultdict(list)
    for r in readcsv(ROOT/'regression.csv'):
        t=r['tag'];c=db[t]
        if t!=r['first_tag'] or len(c['counts'])!=2 or r['adopted_status'] in ('proven_infeasible','invalid_history'):continue
        label=(c.get('profile')or 'two')+'_'+c['plant']+'_'+str(int(c.get('ambient_C',35)))
        groups[label].append(r)
    return groups
def process(label):
    import search as s
    db=cases();items=batches()[label];results=[]
    objects=[]
    for r in items:
        t=r['tag'];c=db[t];s.x.cm.limit=c.get('limit_C',80.)
        if len(c['counts'][0])==2:plant,entry,ini,h,j,H=s.formal.setup(c)
        else:
            plant,entry,ini,h=s.x.plant_entry(c)
            if c['history_period'] is None:
                entry=s.np.array(s.x.cm.old['pair']);ini=plant.idle(entry)
            j,H=s.four.workload(c['counts'],c['scene_s'],10*c['deadline_ms'],10*c['tail_ms'])
        assert s.x.schedule_hash(j)==r['jobs_hash'] and h['safe']
        objects.append(types.SimpleNamespace(plant=plant,tag=t,c=c,ini=ini,entry=entry,j=j,H=H,z=s.np.r_[ini,1.,0.]))
    active=s.four.activate(c['profile']) if c.get('profile') else None
    for obj in objects:
        if active is not None:obj.plant=active
        s.x.cm.matrices=s.px.matrices=obj.plant.mat
        s.x.cm.limit=obj.c.get('limit_C',80.)
        obj.ms,obj.modes,_=s.menus(obj.c,obj.j)
        cols=collections.defaultdict(int);rows=collections.defaultdict(int)
        def head(k,counter):
            it=s.rank(obj,s.cfg(k,k),counter,s.clock()+600.)
            return [(v,p)for a,v,p in s.itertools.islice(it,384)]
        a=head('C0',cols);b=head('U',rows)
        assert len(a)==len(b)==min(384,len(obj.ms[0])*len(obj.ms[1]))
        same_paths=all(x[1]==y[1] for x,y in zip(a,b))
        first=next((i+1 for i,(x,y) in enumerate(zip(a,b)) if x[1]!=y[1]),None)
        results.append(dict(tag=obj.tag,input_sha=key(obj.c),ambient_C=obj.c.get('ambient_C',35),
            top=len(a),full_pairs=cols['leaves'],heap_leaves=rows['leaves'],heap_children=rows['children'],
            same_order=same_paths,first_difference=first,direct_trace_sha=key(a),heap_trace_sha=key(b),
            max_score_error_J=max((abs(x[0]-y[0])for x,y in zip(a,b)),default=0)))
    write('work/prefix_'+label+'.csv',results)
    print(label,len(items),sum(r['same_order']for r in results),flush=True)
if __name__=='__main__':
    if len(sys.argv)>1:process(sys.argv[1])
    else:
        out=[]
        for g in batches():
            subprocess.run([sys.executable,'-I','-S','-B','-X','utf8',__file__,g],check=True)
            out+=readcsv(ROOT/('work/prefix_'+g+'.csv'))
        write('pair_prefix.csv',out)
        pairs={r['tag']:r for r in out}
        allrows=[]
        for r in readcsv(ROOT/'regression.csv'):
            t=r['tag'];t1=r['first_tag']
            reason='unchanged_multiscene' if len(cases()[t]['counts'])>2 else 'unchanged_early' if t1 not in pairs else 'same_prefix' if pairs[t1]['same_order']=='True' else 'unconfirmed'
            allrows.append(dict(row=r['row'],tag=t,first_tag=t1,full_input_hash=r['full_input_hash'],reason=reason,
              proof_reference=t1 if t1 in pairs else None,prefix_test_only=True,stock_status=r['adopted_status'],stock_winner=r['adopted_winner']))
        write('pair_scope.csv',allrows)
        print(collections.Counter(q['reason']for q in allrows))
