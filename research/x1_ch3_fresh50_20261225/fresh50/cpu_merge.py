from analysis50 import *
def merge():
    cpu=read(T/'cpu2.csv')+read(T/'cpu4.csv')
    assert len(cpu)==1350
    data=collections.defaultdict(list)
    for z in cpu:data[z['tag'],z['arm']].append(z)
    refs=['Both','First','NoLocal']
    for t in mc:
        v=load(D/'Ablation'/(t+'.gz'))
        for a in refs:
            rr=data[t,a]
            assert sorted(q['order']for q in rr)==sorted(q['rep']for q in rr)==list('123')
            for q in rr:assert q['winner']==(v['Replay'if a=='Both'else a]['winner']or '')and float(q['cpu'])>0
    ss=[]
    for g,ts in [('all',mc)]+[(m,groups[m])for m in ['F2_120_35','F2_160_35','F4_120_35']]:
        sums={}
        for a in refs:
            vs=[med([float(q['cpu'])for q in data[t,a]])for t in ts]
            sums[a]=sum(vs)
            ss.append(dict(group=g,method=a,N=len(ts),mean=avg(vs),median=med(vs),total=sum(vs),delta_over_full=100*(sum(vs)/sums['Both']-1),full_extra=100*(sums['Both']/sum(vs)-1)))
    save('cpu_mechanism.csv',ss)
if __name__=='__main__':merge()
