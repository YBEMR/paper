from pathlib import Path
import sys,json,itertools,subprocess,os,concurrent.futures,random
R=Path(__file__).resolve().parent
C=json.loads((R/'cases.json').read_bytes())
def groups(method,n):
    for k in [2,4]:
        batch=[t for t in C if t[0] in 'LD' and len(C[t]['counts'][0])==k]
        batch.sort(key=lambda t:(int(t.split('_')[-1]),t[0],-int(t.split('_')[1])))
        if method=='mp':
            yield [method,str(k),*batch]
        else:
            for i in range(n):yield [method,str(k),*batch[i::n]]
def run(a):
    fn='competitors.py' if a[0] in ('cauws','niknafs','Zhou,Li') else 'mp.py'
    p=R.parent/'logs'/('-'.join([a[0],a[1],a[2] if len(a)>2 else 'all'])+'.txt')
    with p.open('a') as f:
        sub=subprocess.run([sys.executable,'-ISB',str(R/fn),*a],stdout=f,stderr=subprocess.STDOUT)
        print(p.name,sub.returncode,flush=True)
    return sub.returncode
if __name__=='__main__':
    m,n=sys.argv[1:3];n=int(n)
    if m in ['thermal','scale']:tasks=[[m,'2']]
    else:
        g=list(groups(m,n))
        tasks=[g[i] for i in sorted(range(len(g)),key=lambda i:i%(len(g)//2))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as exe:
        sys.exit(max(exe.map(run,tasks)))
