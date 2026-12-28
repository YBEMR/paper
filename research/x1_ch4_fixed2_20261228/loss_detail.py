"""Reproduce the two losses without timing and inspect every tuned mapping.
No results of this diagnostic are included in the timing sample.
"""
from pathlib import Path
import os, sys, csv, json
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
import records

with (records.TABLES/'discordant.csv').open() as fp:
    lost={r['tag'] for r in csv.DictReader(fp) if r['reason'].startswith('extra_tuned_')}
assert lost=={'B144_395_18','H144_40_10'}
expected={t:d['arms']['Freq2'] for t,d in records.rows() if t in lost}
assert set(expected)==lost

# Reuse the pinned F-QLDP entry and keep every schedule in memory for analysis.
driver=root/'run.py'
env=dict(__file__=str(driver),__name__="detail",arm="Freq2")
sys.argv=[str(driver),"2","0","6",os.environ.get("DETAIL_CPU","0"),"0"]
src=driver.read_text().split("m=design.checked()")[0]
exec(compile(src,str(driver),"exec"),env)
st,vr,lean,reduced,np=[env[k] for k in ("st","vr","lean","reduced","np")]
m=env["design"].checked()
out=[]
for t in sorted(lost):
    c=m['cases'][t]
    st.menu.cache_clear()
    vr.enable(lean)
    reduced.stats.clear()
    reduced.params=reduced.grid['Freq2']
    saved={}
    def capture(*args,**kwargs):
        p=reduced.retime(*args,**kwargs)
        saved[st.x.schedule_hash(p)]=p.copy()
        return p
    st.x.retime=capture
    rec=next(st.e.records([c]))
    jobs=rec['jobs']
    z=rec['methods']['Proposed']
    old=expected[t]
    assert rec['jobs_hash']==old['jobs'] and z['winner']==old['winner'] and not z['timeout']
    assert list(zip(z['seeds_for_joint'],z['joint_results']))==list(map(tuple,old['pairs']))
    by_scene=jobs[:,0]//10000
    ref=saved[z['winner']][:,0]
    for i,h in enumerate(z['joint_results'],1):
        cert=rec['certificates'][h]
        p=saved[h]
        assert st.x.schedule_hash(p)==h
        assert [cert[k] for k in ('safe','J','peak','upper','mapping')]==old['cert'][h]
        f=p[:,0]
        row=dict(tag=t,rank=i,hash=h,winner=int(h==z['winner']),safe=int(cert['safe']),
                 peak_C=cert['peak'],upper_C=cert['upper'],J=cert['J'],min_slack_ms=cert['slack_ms'],
                 switches=cert['switches'],crossing_jobs=cert['cross'])
        for scene in (0,1):
            mask=by_scene==scene
            prefix=f"s{scene+1}_"
            assert int(mask.sum())==144
            gpu=f<8
            row[prefix+'gpu']=int((mask&gpu).sum())
            row[prefix+'dla']=int((mask&~gpu).sum())
            row[prefix+'changed_device_vs_3']=int((mask&(gpu!=(ref<8))).sum())
            row[prefix+'gpu_top']=int((mask&(f==7)).sum())
            row[prefix+'dla_top']=int((mask&(f==11)).sum())
            row[prefix+'gpu_by_class']=json.dumps([int((mask&gpu&(jobs[:,1]==k)).sum()) for k in (0,1)])
        out.append(row)
assert len(out)==6
records.write('loss_detail',out)
print("PASS",len(out),"reproduced F-QLDP mappings")
