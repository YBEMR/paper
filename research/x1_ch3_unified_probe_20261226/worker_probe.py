"""Diagnostic arms on immutable X1. Original and published controls are invoked directly."""
import sys,os,hashlib,fcntl,json,gzip,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['SIX']]
from inputs_probe import S,Z,P,cross,tp,wide,cases,jobs
import modes as md
from modes import np,cm,u,solvers,with_globals,source

def prefix4(M,ms,md,j,H,cl,row):
    M.organize()
    layers=[];first=[]
    for z in M.stages:
        n,m,d,cost,distinct,rep=z
        idx=list(distinct)[:8]
        first.append(d[m[idx[0]]])
        layers.append([(i,float(cost[i]),d[m[i]])for i in idx])
    beam=[(0.,(),np.array([],dtype=np.int64),None)]
    row['partial']=0;row['cut']=[]
    for k,layer in enumerate(layers,1):
        children=sorted(((score+v,path+(i,),s,a)for score,path,s,_ in beam for i,v,a in layer),
                        key=lambda x:(round(x[0],10),x[1]))
        beam=[];cut=0
        for score,path,s,opt in children:
            states=np.concatenate([s,opt])
            if k==len(layers):row['checks']+=1
            else:row['partial']+=1
            p,ok=cm.replay(j[:len(states)],states,H,cl)
            if not ok:cut+=1;continue
            beam.append((score,path,states,p))
            if len(beam)==4:break
        row['cut'].append(cut)
        if not beam:break
    if beam:
        row['taken']=[x[1]for x in beam]
        return [x[3]for x in beam]
    # Same full-clock fallback as published Unified, on the additive first path.
    states=np.concatenate(first);high=np.where(states<8,7,11)
    raised=int(np.count_nonzero(states!=high))
    row['replay']=dict(source=states,raised=raised,passed=False)
    if raised:
        row['checks']+=1
        p,ok=cm.replay(j,high,H,cl)
        if ok:
            row['replay']['passed']=True
            return [p]
    return []

rank=('ScoreOnly(ms,md,j,H,cl,plant,ini,c)','ScoreOnly(ms,md,j,H,cl,plant,np.zeros_like(ini),c)')
freq=('L,tr*plant.beta,','L,np.zeros_like(tr),')
solvers.update(Prefix4=with_globals(u.solve,screen=prefix4),RankOnly=source(u.solve,[freq]),DPOnly=source(u.solve,[rank]))
# For two scenes R8 contains <= 64 paths. Allow all to reach the same downstream DP.
solvers['Wide']=source(u.solve,[('len(row[\'after\'])<=PATHS','len(row[\'after\'])<=64')],{'screen':with_globals(u.screen,PATHS=64)})
def arms(t):
    if t in cross:return ['Unified','Sequential','Prefix4']
    if t in tp:return ['Unified','Reference','RankOnly','DPOnly']
    return ['Wide']
def key(x):return hashlib.sha256(('p-2631c96/'+x).encode()).hexdigest()
def launch():
    cpu=int(sys.argv[1]);os.sched_setaffinity(0,{cpu})
    md.warm(2)
    print('warm',cpu,flush=True)
    seq=sorted(jobs(),key=lambda t:(0 if t in cross else 1 if t in tp else 2,key(t)))
    for t in seq:
        dest=S/'obs'/(t+'.gz')
        if dest.is_file():continue
        with (S/'locks'/t).open('a+')as fd:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:continue
            if dest.exists():continue
            order=sorted(arms(t),key=lambda a:key(t+'/'+a))
            out={a:md.solve(cases[t],a)for a in order}
            assert len({q['row']['jobs']for q in out.values()})==1
            assert len({tuple(q['row']['menu'])for q in out.values()})==1
            v=dict(tag=t,results=out,core=cpu)
            raw=json.dumps(v,separators=(',',':'),default=cm.serial,allow_nan=False).encode()
            tmp=dest.with_suffix('.part')
            tmp.write_bytes(gzip.compress(raw,compresslevel=1,mtime=0))
            tmp.replace(dest)
            print(t,*[(a,r['row']['status'],len(r['row']['initial']))for a,r in out.items()],flush=True)
if __name__=='__main__':launch()
