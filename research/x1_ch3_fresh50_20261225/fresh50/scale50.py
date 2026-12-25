"""Same seeded task prefix from 2 through 8 scenes, interleaved lengths, process CPU time."""
import sys,time,random,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mpf import *
def runscale(t):
    v=solve(test[t],'Both')
    v.update(arm='Scale',tag=t)
    write('Scale',t,v)
    return t
def main_scale(w):
    v=[(i,(k-2-i)%7,(f'Q{k}_{i:02d}'if k>=3 else f'F2_120_35_{i:02d}')) for k in range(2,9)for i in range(1,51)]
    tags=[t for a,b,t in sorted(v)if not output('Scale',t).exists()]
    launch(2)
    start=time.perf_counter()
    with mpx.get_context('fork').Pool(w)as pool:
        for i,t in enumerate(pool.imap_unordered(runscale,tags),1):
            if i%10==0 or i==len(tags):print(i,len(tags),round(time.perf_counter()-start,1),flush=True)
if __name__=='__main__':main_scale(int(sys.argv[1]))
