"""Describe changes in the 750-input hot panels without attributing them to either solver."""
import sys,csv,json,lzma,collections
from pathlib import Path
from statistics import fmean
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import RADIUS,FIXED,manifest
import bundle as io
def collect():
    old=json.loads(lzma.open(FIXED/'manifest.json.xz','rb').read())
    results=[]
    for name,f,B in [('selection',RADIUS/'tables/paired.csv',old['blocks128_first_class']),
                     ('new',io.TABLES/'paired.csv',manifest()['hot_base'])]:
        with f.open() as fh:hot=[r for r in csv.DictReader(fh) if r['group']=='hot']
        assert len(hot)==750 and len(B)==50
        for key,x in [('all',hot)]+[(f"rate_{r}",[v for v in hot if int(v["rate"])==r]) for r in (144,152,160)]:
            for arm in io.ARMS:
                outcomes=collections.Counter(a[arm+"_status"] for a in x)
                results.append(dict(data=name,group=key,method=arm,n=len(x),bases=len(B),
                      mean_first_class_pct=round(100*fmean((a+b)/256 for a,b in B),8),
                      mean_abs_change_pp=round(100*fmean(abs(a-b)/128 for a,b in B),8),
                      **{s:outcomes[s] for s in ("ok","proof","empty","timing","temperature")}))
    io.write("hot_mix",results)
if __name__=="__main__":collect()
