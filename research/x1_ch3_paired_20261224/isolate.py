"""One isolated replay of every CAuWS input. Keep the first pass intact."""
import sys,subprocess
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from data import P, C, path
if len(sys.argv)==1:
    (P/'CAserial').mkdir(parents=True,exist_ok=True)
    for k in (2,4):
        subprocess.run([sys.executable,'-ISB',str(Path(__file__).resolve()),str(k)],check=True)
else:
    import competitors as comp
    from batch import groups
    k=int(sys.argv[1]);comp.init(k)
    def out(a,t):
        assert a=='cauws'
        return path('CAserial',t)
    store=comp.store
    def save(fp,z):
        assert z['arm']=='cauws'
        store(fp,dict(z,arm='CAserial'))
    comp.out=out;comp.store=save
    for m,d,*tags in groups('cauws',1):
        if int(d)==k:
            for t in tags:
                assert path('cauws',t).exists()
                comp.run(t,C[t],m)
