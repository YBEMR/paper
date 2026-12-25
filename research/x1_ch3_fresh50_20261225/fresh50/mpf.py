"""Fresh run of the locked research version and both in-house references. No archived candidate is loaded."""
import sys,os,time,json,random,gzip,hashlib,multiprocessing as mpx
from pathlib import Path
HOME=Path(__file__).resolve().parent;ROOT=HOME.parent
sys.path[:0]=[str(ROOT/'simplify'),str(HOME)]
import matched_four as experiment
import individual
from matched_four import init,local,st,runners,s,cm,px,x,base_modes,recommended,tunedfn
import direct as ds
original=st.menu
main=json.load(open(HOME/'study/cases.json'));scales=json.load(open(HOME/'meta/scale.json'));heat=json.load(open(HOME/'meta/heat.json'))
ablate=set(json.load(open(HOME/'meta/mechanism.json')))
test=main|scales|heat
def output(name,t):
    return HOME/'results'/name/(t+'.gz')
def write(name,t,data):
    f=output(name,t);f.parent.mkdir(exist_ok=True,parents=True)
    tt=f.with_suffix('.tmp'+str(os.getpid()))
    tt.write_bytes(gzip.compress(json.dumps(data,separators=(',',':'),allow_nan=False,default=cm.serial).encode(),compresslevel=3,mtime=0))
    tt.replace(f)
def solve(c,name):
    local.modes=base_modes if name=='Exact' else recommended.assignment
    if name=='Exact':st.menu=original;engine=full;mode='J'
    elif name=='Global':st.menu=tunedfn('Global');engine=full;mode='R8x4'
    elif name in ('Both','NoLocal','First'):
        engine=lean;mode={'NoLocal':'G8x4','First':'R8x1'}.get(name,'R8x4')
        st.menu=experiment.menu
    else:raise ValueError(name)
    v=engine(c,mode,True)
    if name!='Exact':
        assert v.get('tuned',0)<=4 and v.get('local',0)<=8*len(c['counts'])
    return v
def launch(k):
    global full,lean
    init(k);full,lean=runners();ds.methods['G8x4']=('G8','always',4,4)
    warm=json.load(open(ROOT/'cases.json'))[f'L{k}_120_01']
    for name in ('Both','Global','Exact'):
        v=solve(warm,name);assert v.get('winner')
    print('ready',k,time.ctime(),flush=True)
def work(job):
    t,names=job
    for order,name in enumerate(names):
        if output(name,t).exists():continue
        v=solve(test[t],name)
        v.update(tag=t,arm=name,order=order)
        write(name,t,v)
    return t
def run(k,w,mode):
    src={'main':main,'scale':scales,'heat':heat}[mode]
    tags=sorted(t for t,v in src.items()if len(v['counts'][0])==k)
    rng=random.Random(432434+k);rng.shuffle(tags)
    jobs=[]
    for i,t in enumerate(tags):
        names=[['Both','Global','Exact'],['Global','Exact','Both'],['Exact','Both','Global'],['Both','Exact','Global'],['Global','Both','Exact'],['Exact','Global','Both']][i%6]if mode=='main'else ['Both']
        if any(not output(a,t).exists()for a in names):jobs.append((t,names))
    rng.shuffle(jobs);launch(k);t0=time.perf_counter()
    with mpx.get_context('fork').Pool(w) as pool:
        for i,t in enumerate(pool.imap_unordered(work,jobs),1):
            if i%10==0 or i==len(jobs):print(i,len(jobs),round(time.perf_counter()-t0,2),flush=True)
if __name__=='__main__':run(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3])
