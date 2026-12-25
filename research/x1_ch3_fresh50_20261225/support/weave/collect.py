from data_w import *
hold=json.load(open(D/'held.json'));conf=json.load(open(D/'final.json'))
allw={**allcases,**hold,**conf}
def folder(t):return 'raw'if t in allcases else ('held'if t in hold else 'confirm')
def get(t):
    out=rd(D/folder(t)/(t+'.gz'))
    if t not in conf:out.update(rd(D/'revised'/(t+'.gz')))
    return out
def groups(t):
    if t in allcases:
        z=['history1408']
        if t in prev:z+=['main800','orig640'if t in dev else 'prior160']
        if t in thermal:z+=['thermal147']
        if t in fresh or t in triples or t in last:
            z+=['added461','pair221' if t in fresh else('triple120' if t in triples else 'final120')]
        if t in seven:z+=['seven']
        if t in focus:z+=['old27']
        if t.startswith('D2_19_'):z+=['D19']
        if t.startswith('D2_19_')or t.startswith('Z_tail_120_19'):z+=['grid72']
        if t.startswith('Y_22_'):z+=['Y22']
        if t.startswith('A_120_19'):z+=['A19']
        if t.startswith('Z_mid_120_19'):z+=['mid19']
    elif t in hold:
        if t.startswith('X_mix_'):z=['mixed192','mixed'+str(allw[t]['deadline_ms'])]
        else:z=['target61','X_'+t.split('_')[1]]
    else:z=['blind256','blind'+str(allw[t]['deadline_ms'])]
    return z
def parse(t,arm,b,v):
    c=allw[t];refb=b['winner'];w=v['winner'];J=(v.get('cert')or {}).get('J');E=(b.get('cert')or{}).get('J')
    status='both_fail'if not refb and not w else ('lost'if not w else 'added'if not refb else 'paired')
    return dict(tag=t,arm=arm,group=groups(t)[0],counts=c['counts'],D=c['deadline_ms'],limit=c['limit_C'],status=v['status'],outcome=status,ref=refb,winner=w,refJ=E,J=J,
         saving=100*(1-J/E)if J and E else None,upper=(v.get('cert')or{}).get('upper'),peak=(v.get('cert')or{}).get('peak'),menu_equal=int(v.get('menu')==b.get('menu')),
         ncfg=v.get('sizes'),trials=v.get('local',0),tuned=v.get('tuned',0),raw=v.get('raw',0),probes=v.get('checks_bound',0))
def summarize(group,arm,rs):
    c=[r for r in rs if r['outcome']=='paired'];n=len(rs);m=len(c)
    b=sum(bool(r['ref'])for r in rs);a=sum(bool(r['winner'])for r in rs)
    z=[r['saving']for r in c]
    return dict(group=group,arm=arm,n=n,base=b,ok=a,added=a-m,lost=b-m,points=100*(a-b)/n,paired=m,identical=sum(r['ref']==r['winner']for r in c),same_menu=sum(r['menu_equal']for r in rs),
          mean=stats.mean(z)if m else None,median=stats.median(z)if m else None,pooled=100*(1-sum(r['J']for r in c)/sum(r['refJ']for r in c))if m else None,
          better=sum(x>1e-7 for x in z),worse=sum(x< -1e-7 for x in z),loss01=sum(x<-.1 for x in z),loss05=sum(x<-.5 for x in z),
          best=max(z,default=None),worst=min(z,default=None),worst_tag=min(c,key=lambda r:r['saving'])['tag'] if m else None,
          **{u:sum(r[u]for r in rs)for u in ['trials','probes','raw','tuned']})
def collect():
    table=[];gp=collections.defaultdict(list)
    for t in sorted(allw):
        z=get(t)
        for a,v in z.items():
            r=parse(t,a,z['B'],v);table.append(r)
            assert r['tuned']<=4 and r['probes']<=384 and (not r['winner'] or r['upper']<=r['limit'])
            for g in groups(t):gp[g,a].append(r)
    sums=[summarize(g,a,x)for (g,a),x in gp.items()]
    savecsv(OUT/'cases.csv',table);savecsv(OUT/'summary.csv',sums)
    savecsv(OUT/'changes.csv',[r for r in table if r['ref']!=r['winner']])
    for r in sums:
        if (r['group']in ['main800','orig640','mixed192','blind256','added461','thermal147','history1408','grid72','target61','seven','D19','Y22','blind19','blind22']and r['arm']in ['GM','Max','Global','Two','Broad'])or (r['group']=='seven'):
            print(*[r[k] for k in ('group','arm','base','ok','added','lost','paired','identical','worse','loss01')],*[round(r[k]or 0,4)for k in ['mean','worst','best']])
if __name__=='__main__':collect()
