"""Original comparison driver; distribute complete cases without splitting a setting."""
import sys,os,time,random,json,multiprocessing as mp,pathlib
P=pathlib.Path(__file__).resolve().parent
os.environ['X']=str(P.parent/'exact')
for name in ['OPENBLAS','MKL','NUMBA','OMP','NUMEXPR','BLIS']:os.environ[name+'_NUM_THREADS']='1'
sys.path.insert(0,str(P/'study'))
import competitors as m
def go(t):
    for a in methods:
        m.run(t,m.cases[t],a)
    return t
def child():
    os.sched_setaffinity(0,{cp[(mp.current_process()._identity[0]-1)%len(cp)]})
def launch(k,arm,workers):
    global methods,cp
    cp=sorted(os.sched_getaffinity(0));methods=arm.split(',')
    tags=sorted(t for t in m.cases if t.startswith('F%d_'%k) and not all(m.out(a,t).exists()for a in methods))
    random.Random(654+k).shuffle(tags)
    m.init(k)
    if 'Zhou' in methods:
        t='F%d_120_35_01'%k
        go(t)
    print('start',k,methods,len(tags),time.ctime(),cp,flush=True);start=time.monotonic()
    if workers==1:
        for t in tags:go(t)
    else:
        with mp.get_context('fork').Pool(workers,initializer=child) as pool:
            for i,v in enumerate(pool.imap_unordered(go,tags),1):
                if i%10==0:print('completed',i,len(tags),round(time.monotonic()-start,1),flush=True)
    print('done',k,methods,time.ctime(),flush=True)
if __name__=='__main__':launch(int(sys.argv[1]),sys.argv[2],int(sys.argv[3]))
