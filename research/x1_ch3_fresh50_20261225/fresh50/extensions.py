"""Paired controls for changes in the solvable subset, exceptional inputs and hardware timing."""
from analysis50 import *
def subgroups(db):
    # These estimates condition on success across all three levels for each reference.
    pairs=[];joint=[]
    for k in (2,4):
        for axis,params in [('rate',[(80,35),(120,35),(160,35)]),('deadline',[(120,19),(120,25),(120,35)])]:
            def tag(i,p):return f'F{k}_{p[0]}_{p[1]}_{i:02d}'
            for a in base:
                for sample,algs in [('fixed_pair',['Both',a]),('fixed_five',five)]:
                    ids=[i for i in range(1,51) if all(db[tag(i,p),method]['winner']for p in params for method in algs)]
                    for p in params:
                        z=compare(db,[tag(i,p)for i in ids],'Both',a,f'F{k}_{p[0]}_{p[1]}',sample)
                        pairs.append(dict(axis=axis,K=k,**z))
            for p in params:
                g=f'F{k}_{p[0]}_{p[1]}';ts=groups[g];common=fixed(db,ts,five)
                joint.append(dict(axis=axis,group=g,K=k,r=p[0],deadline=p[1],n_common=len(common),**{a:avg([db[t,a]['J']for t in common])for a in seven if all(db[t,a]['J']for t in common)}))
    save('balanced.csv',pairs);save('common_J.csv',joint)
def changes(db):
    rows=[];tally=[];cost=[]
    for g,ts in groups.items():
        for alt in ['cauws','CArepeat']:
            methods=['Zhou','Li',alt,'niknafs']
            code=collections.Counter()
            for t in ts:
                r=db[t,'Both']
                wins=[a for a in methods if db[t,a]['J']]
                if r['J']:why='unique' if not wins else 'all' if len(wins)==4 else 'shared'
                elif wins:why='miss'
                elif any(db[t,a]['status']in ('proven_infeasible','proof')for a in seven):why='proof'
                else:why='unsolved'
                code[why]+=1
                if g=='total':
                    rows.append(dict(series=alt,tag=t,outcome=why,succeeded=' '.join(wins),status=r['status'],orig=db[t,'Exact']['status'],previous=db[t,'Global']['status'],counts=main[t]['counts'],local=r.get('local'),checks=r.get('checks'),tuned=r.get('tuned')))
            tally.append(dict(group=g,series=alt,N=len(ts),**{c:code[c]for c in ['unique','shared','all','miss','proof','unsolved']}))
        for a in ['Exact','Global','Both']:
            rows2=[db[t,a]for t in ts]
            cost.append(dict(group=g,method=a,N=len(ts),cpu=sum(r['cpu']for r in rows2),mean_cpu=avg([r['cpu']for r in rows2]),median_cpu=med([r['cpu']for r in rows2]),**{z:sum(r.get(z)or 0 for r in rows2) for z in ['local','checks','raw','tuned']}))
    save('outcomes.csv',rows);save('outcome_totals.csv',tally);save('work.csv',cost)
    for t in mc:
        assert (db[t,'NoLocal']['jobs']or '')==(db[t,'Replay']['jobs']or '')
    save('ablation_per_case.csv',[dict(tag=t,**{a:db[t,a]['J']for a in ['Both','First','Before','NoLocal','OneLevel','Sequential','SeqBefore']},**{'saving_vs_'+a:pct(db[t,'Both']['J'],db[t,a]['J'])for a in ['First','Before','NoLocal','OneLevel','Sequential']})for t in mc])
def focus(db):
    # All relative advantages are recomputed on fixed IDs. No resampling test of the deployment population.
    rows=[]
    for g,ts in groups.items():
        for a in base+['Exact','Global','CArepeat']:
            vs=[(t,pct(db[t,'Both']['J'],db[t,a]['J'])) for t in fixed(db,ts,['Both',a])]
            vs.sort(key=lambda q:abs(q[1]),reverse=True)
            rows.append(dict(group=g,ref=a,n=len(vs),mean=avg([v for t,v in vs]),mean_trim1=avg([v for t,v in vs[1:]]),mean_trim3=avg([v for t,v in vs[3:]]),gain_median=med([v for t,v in vs]),top=vs[0][0]if vs else ''))
    save('outliers.csv',rows)
if __name__=='__main__':
    db=loadall(True);collate(db);mech(db);many(db)
    subgroups(db);changes(db);focus(db)
