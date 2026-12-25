from inputs_q import *
fresh=json.load(open(Q/'fresh.json'));triples=json.load(open(Q/'triples.json'));last=json.load(open(Q/'final.json'))
allcases={**prev,**thermal,**fresh,**triples,**last}
def get(t,partial=False):
    k=len(allcases[t]['counts'][0])
    if t in last:return rd(Q/'final'/(t+'.gz'))
    z=rd(Q/('raw' if t in prev or t in thermal else ('new' if t in fresh else 'triple'))/(t+'.gz'))
    if k==2:
        if t not in triples:z.update(rd(Q/'pairs'/(t+'.gz')))
        if not partial:z.update(rd(Q/'shared'/(t+'.gz')))
    else:
        for a in ['Pair','Ponly','Wide','Shared']:z[a]=z['B']
    if t in thermal or t in prev:z['TC_2']=z['B'] if k==4 else z['TC']
    return z
def label(t):
    if t in dev:return 'dev640'
    if t in W:return 'prev160'
    if t in thermal:return 'thermal147'
    if t in fresh:return 'two221'
    if t in triples:return 'three120'
    if t in last:return 'final120'
def summary(g,a,rs):
    diff=[r['pct']for r in rs if r['pct']is not None];suc=[r for r in rs if r['winner']]
    common=[r for r in rs if r['pct']is not None];lost=sum(bool(r['ref'])and not r['winner']for r in rs)
    ref=sum(bool(r['ref']) for r in rs)
    gain=sum(bool(r['winner'])and not r['ref']for r in rs)
    n=len(rs)
    return dict(group=g,arm=a,n=n,ref=ref,solved=len(suc),added=gain,lost=lost,points=100*(gain-lost)/n,common=len(common),
        same_winner=sum(r['ref']==r['winner']for r in common),mean=stats.mean(diff)if diff else None,
        pooled=100*(1-sum(r['J']for r in common)/sum(r['base_J']for r in common))if diff else None,
        better=sum(v>1e-7 for v in diff),worse=sum(v< -1e-7 for v in diff),loss01=sum(v<-.1 for v in diff),loss05=sum(v<-.5 for v in diff),
        worst=min(diff,default=None),best=max(diff,default=None),empty=sum(r['empty']for r in rs),novalid=sum(r['nomap'] for r in rs),
        proof=sum(r['status']=='proof'for r in rs),bad_history=sum(r['status']=='bad_history'for r in rs),
        local=sum(r['local']for r in rs),tuned=sum(r['tuned']for r in rs))
def process(partial=False):
    rec=[];groups=collections.defaultdict(list);gains=[];origs=[]
    for t,c in allcases.items():
        if partial and t in last:continue
        z=get(t,partial);b=z['B'];g=label(t);k=len(c['counts'][0]);base=(b.get('cert')or{}).get('J')
        gs=[g]
        if t in prev:gs+=['std800',f'k{k}',f'K{k}'+g]
        if t in focus:gs+=['focus27']
        if t.startswith('D2_19')or t.startswith('L2_160'):gs+=['_'.join(t.split('_')[:2])]
        if t in thermal:gs+=[group(t)]
        if t in fresh:gs+=['_'.join(t.split('_')[:4])]
        if t in triples:gs+=['_'.join(t.split('_')[:3])]
        if t in last:gs+=[t[:4]]
        if t in W and t.startswith('W2_2_160'):gs+=['W_160']
        for a,v in z.items():
            h=v['winner'];cert=v.get('cert')or{};E=cert.get('J')
            assert bool(h)==(v['status']=='ok')
            if h:assert cert['safe']and cert['upper']<=c['limit_C'] and not cert['unc']
            r=dict(tag=t,group=g,K=k,scenes=len(c['counts']),counts=c['counts'],deadline_ms=c['deadline_ms'],arm=a,status=v['status'],winner=h,J=E,base_J=base,ref=b['winner'],
                   pct=100*(1-E/base)if base and E else None,peak=cert.get('peak'),upper=cert.get('upper'),limit=c['limit_C'],local=v.get('local',0),tuned=v.get('tuned',0),
                   empty=int(0 in v.get('sizes',[])),nomap=int(v.get('raw',-1)==0 and 0 not in v.get('sizes',[])),sizes=v.get('sizes'),probes=v.get('checks_bound'),menu=v.get('menu'))
            rec.append(r)
            for sub in gs:groups[sub,a].append(r)
            if bool(h)!=bool(b['winner'])or (E and base and abs(r['pct'])>1e-7):gains.append(r)
        if t in prev and t not in focus and not b['winner']and orig[t]['status']=='no_solution':origs.append(t)
    agg=[summary(g,a,rs)for (g,a),rs in groups.items()]
    if not partial:
        savecsv(OUT/'results.csv',rec);savecsv(OUT/'changes.csv',gains);savecsv(OUT/'summary.csv',agg)
    for r in agg:
        if (r['group']in ['std800','dev640','prev160','thermal147','two221','three120','final120'] and (r['arm']in ['Shared','Pair','TC','TC_2','TC3','TC4','Last','TC1','TC2','TC6','Wide']or (r['group']=='dev640'))):
            print(*(r[k] for k in ['group','arm','ref','solved','added','lost','same_winner']),*(round(r[k]or 0,4) for k in ['mean','worst']),r['loss01'])
if __name__=='__main__':process('partial'in sys.argv)
