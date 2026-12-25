"""Wall-limit sensitivity. Separate append-only folder, predeclared all affected cases; no best-of-run selection."""
import sys,time,subprocess,os,json
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from monitor import D,late,load
def worker(k,group):
    from compare import m
    m.init(k);(D/'CAcheck').mkdir(exist_ok=True)
    m.out=lambda a,t: D/'CAcheck'/(t+'.gz')
    for t in group:
        assert t.startswith('F%d_'%k)and late(load(D/'cauws'/(t+'.gz')))
        m.run(t,m.cases[t],'cauws')
def scan():
    cases=json.load(open(P/'study/cases.json'))
    remaining=set(cases);trigger=set()
    while True:
        for t in sorted(remaining):
            f=D/'cauws'/(t+'.gz')
            if f.exists():
                if late(load(f)):trigger.add(t)
                remaining.remove(t)
        missing=sorted(t for t in trigger if not (D/'CAcheck'/(t+'.gz')).exists())
        print('queue',len(remaining),len(trigger),len(missing),time.ctime(),flush=True)
        if not remaining and not missing:
            (P/'tables'/'late.json').write_text(json.dumps(sorted(trigger),indent=1)+'\n');break
        if len(missing)<6 and remaining:
            time.sleep(15);continue
        for k in (2,4):
            todo=[t for t in missing if t.startswith(f'F{k}_')]
            if todo:subprocess.run([sys.executable,'-ISB',__file__,str(k),*todo],check=True)
if __name__=='__main__':
    if len(sys.argv)==1:scan()
    else:worker(int(sys.argv[1]),sys.argv[2:])
