from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from trial import *
orig=allcases|json.load(open(D/'held.json'))
revnames=['Max','Global','GM']
def newset():
    rng=random.Random(122570);done={(c['deadline_ms'],tuple(map(tuple,c['counts'])))for c in orig.values()}
    results={}
    for d,tot in itertools.product([19,22],[90,96,100,108,110,120,130,132]):
        opt=[(x,tot-x)for x in range(math.ceil(.25*tot),math.floor(.75*tot)+1)if (x,tot-x)!=(36,84)]
        for num in range(16):
            while True:
                a=tuple(rng.sample(opt,2 if num<8 else 3))
                if (d,a)not in done:break
            done.add((d,a))
            t=f'Vfy_{d}_{tot}_{num+1:02d}';results[t]=dict(prev[seven[0]],id=t,counts=list(map(list,a)),deadline_ms=d)
    return results
def shifted(pool,n,g,d,low,high,window,a):
    vs=combinations(pool,n,g,d,low,high,window,'Two')
    if a=='Global'or high[0]!=0:return vs
    return [(*v[:5],max(n[1]//2,v[3]),*v[6:])if v[4]==0 and v[5]==n[1]-1 and 0<v[3]<n[1] else v for v in vs]
def adapt():
    origsrc=inspect.getsource(base.gen)
    old=install()
    ns=dict(vars(base),variants=shifted,modes=modes2)
    src=origsrc.replace('len(recipes)==4*len(pool)','len(recipes)<=4*len(pool)').replace('    window=min(','''    if a in ('Global','GM') and np.max(bnd[0,8:])>0:
        return proposed.candidate_menu(n,dl,tail)
    window=min(''')
    exec(compile(src,'revised_formula','exec'),ns);revgen=ns['gen']
    def gen(n,dl,tail,a,trace=None):
        return (revgen if a in revnames else old)(n,dl,tail,a,trace)
    base.gen=gen
    return gen
def job(t):
    path=folder/(t+'.gz')
    if path.exists():return
    c=casesw[t]
    if t in orig:
        pre=rd(D/('raw' if t in allcases else 'held')/(t+'.gz'))
        if pre['B']['status']in ('bad_history','proof')or len(c['counts'][0])==4:
            out={a:pre['B']for a in revnames}
        else:
            def key(a):return tuple(base.memomenu(tuple(n),10*c['deadline_ms'],10*c['tail_ms'],a)for n in c['counts'])
            bank={key(a):pre[a]for a in ['B','Two']};out={}
            miss=[a for a in revnames if key(a) not in bank]
            if miss:
                study.names=miss;merged=study.bundle(c)
                for a in miss:bank[key(a)]=merged[a]
            out={a:bank[key(a)]for a in revnames}
    else:
        study.names=['B','Two',*revnames];out=study.bundle(c)
    s.save(path,out)
    print(t,*[round(s.wl(v,'J'),5)if v.get('winner')else '-'for v in out.values()],flush=True)
def main(cores):
    global casesw,folder
    z=newset();assert z==json.load(open(D/'final.json'))
    adapt();study.names=['B','Two',*revnames]
    study.bundle(prev[seven[0]])
    for folder,casesw in [(D/'confirm',z),(D/'revised',orig)]:
        folder.mkdir(exist_ok=True)
        import time
        todo=[t for t in casesw if not (folder/(t+'.gz')).exists()]
        with multiprocessing.get_context('fork').Pool(cores)as p:
            while todo:
                ready=[t for t in todo if t not in allcases or (D/'raw'/(t+'.gz')).exists()]
                if not ready:time.sleep(3);continue
                list(p.imap_unordered(job,ready));todo=[t for t in todo if t not in ready]
if __name__=='__main__':
    if len(sys.argv)==1:(D/'final.json').write_text(json.dumps(newset(),indent=1))
    else:main(int(sys.argv[1]))
