"""One isolated process per case. Only serial invocations qualify as fresh timing."""
import sys,os,subprocess,json,concurrent.futures,pathlib,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'algorithm'))
from common_io import *
def launch(stage,t,versions=None,skip=True):
    p=ROOT/'evidence'/stage/(t+'.json.gz')
    if skip and p.exists():return
    argv=[sys.executable,'-I','-S','-B','-X','utf8',str(ROOT/'algorithm'/'execute.py'),stage,t]
    if versions is not None:argv.append(json.dumps(versions))
    d=ROOT/'work'/stage;d.mkdir(parents=True,exist_ok=True)
    with (d/(t+'.log')).open('wb')as f:
        ret=subprocess.run(argv,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
    if ret.returncode or not p.exists():
        print('error',stage,t,(d/(t+'.log')).read_text('utf8',errors='replace')[-880:],flush=True)
        raise RuntimeError(t)
    print('OK',stage,t,time.strftime('%H:%M:%S'),flush=True)
def batch(stage,specs,n=2):
    with concurrent.futures.ThreadPoolExecutor(n)as ex:
        futures=[ex.submit(launch,stage,t,v)for t,v in specs.items()]
        for r in concurrent.futures.as_completed(futures):r.result()
if __name__=='__main__':
    stage=sys.argv[1]
    if stage=='budget':
        tags=design['focus']
        assert all((ROOT/'evidence/reference'/(s+'.json.gz')).exists() for s in tags)
        batch(stage,{t:None for t in tags[:1]+['four_mix_8','heavy_8']+[a for a in tags[1:] if a not in ('four_mix_8','heavy_8')]})
    else:batch(stage,read(ROOT/'protocols'/(stage+'.json')),int(sys.argv[2]) if len(sys.argv)>2 else 2)
