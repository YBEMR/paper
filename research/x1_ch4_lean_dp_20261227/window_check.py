"""Check WindowLite against a paired unmodified AS2 run."""
import analyze as a
import os,sys
from pathlib import Path
from statistics import fmean
def check():
    folder=Path(os.environ.get('WINDOW_LOG',a.root/'window_records'))
    values={};paired=[]
    for t,d in a.pack_or_read(folder,sys.argv[1]if len(sys.argv)>1 else None):
        assert t not in values
        u=d['AS2'];w=d['WindowLite']
        assert all(u.get(key)==w.get(key)for key in ('pairs','cert','status','winner','checks','jobs','menu'))
        for r in [u,w]:
            assert r['winner']==min((h for h,z in r['cert'].items()if z[0]),key=lambda h:(r['cert'][h][1],h),default=None)
        values[t]=d
        paired.append(dict(tag=t,status=u['status'],AS2_cpu_ms=u['cpu']*1000,WindowLite_cpu_ms=w['cpu']*1000,
            AS2_dp_wall_ms=u['dp']*1000,WindowLite_dp_wall_ms=w['dp']*1000))
    assert sorted(values)==a.tags
    a.table('window_paired',paired)
    main=Path(os.getenv('LOGDIR',a.root/'observations'))
    if main.is_dir():
        count=0
        for t,d in a.archive_rows(main):
            assert all(values[t]['AS2'][k]==d['AS2'][k]for k in ('pairs','cert','status','winner','checks'))
            count+=1
        assert count==len(a.tags)
        print('Main batch verified against window batch')
    def report(label,tags):
        def mean(arm,k):return 1000*fmean(values[t][arm][k] for t in tags)
        orig=mean('AS2','cpu');new=mean('WindowLite','cpu')
        dp=mean('AS2','dp');d=mean('WindowLite','dp')
        return dict(panel=label,n=len(tags),success=sum(bool(values[t]['AS2']['winner'])for t in tags),
            AS2_cpu_ms=orig,WindowLite_cpu_ms=new,cpu_saved_pct=(1-new/orig)*100,
            AS2_dp_wall_ms=dp,WindowLite_dp_wall_ms=d,dp_wall_saved_pct=(1-d/dp)*100 if dp else None)
    sub={'all':a.tags}
    for axis in ['rate','deadline','scenes','ambient']:
        sub[axis]=[x['tag']for x in a.m['layout']if x['axis']==axis] if axis!='ambient' else [x['tag']for x in a.m['thermal']]
    a.table('window_only',[report(k,g) for k,g in sub.items()])
    print('PASS paired lightweight bounds',len(values))
if __name__=='__main__':check()
