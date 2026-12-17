"""Apply the same deterministic first-slot diagnostic to the remaining safe cases."""
from pathlib import Path
import sys,collections,csv,gzip,json,subprocess,concurrent.futures
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'src'))
import equalwork as ew
cases=json.loads((R.parent/'pilot/algorithm/cases.json').read_text())
reference=json.loads(gzip.decompress((R/'refs/third.json.gz').read_bytes()))
extra=[t for t,r in reference.items() if r['status']=='safe' and t not in ew.TAGS]
assert len(extra)==98

def dispatch(tags):
    data=subprocess.check_output([sys.executable,'-I','-S','-B',__file__,*tags],text=True)
    rows=json.loads(data)
    assert len(rows)==len(tags)*len(ew.ARMS)*len(ew.CAPS)
    return rows

def main():
    groups=collections.defaultdict(list)
    for t in extra:
        c=cases[t]
        groups[len(c['counts'][0]),c.get('profile',c['plant'].split('-')[-1])].append(t)
    jobs=[]
    for ts in groups.values():
        cnt=(len(ts)+19)//20
        ts.sort(key=lambda t:-len(cases[t]['counts']))
        jobs.extend(ts[i::cnt] for i in range(cnt))
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for block in pool.map(dispatch,sorted(jobs,key=lambda j:-len(j))):
            rows.extend(block)
            print(len(rows),flush=True)
    assert {r['tag'] for r in rows}==set(extra)
    assert len({(r['tag'],r['arm'],r['n']) for r in rows})==len(rows)
    for t in extra:
        assert len({r['seed_best_id'] for r in rows if r['tag']==t and r['n']==20})==1
    with (R/'tables/extension.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

if __name__=='__main__':
    if len(sys.argv)>1:
        ew.TAGS=sys.argv[1:]
        ew.child(len(cases[ew.TAGS[0]]['counts'][0]))
    else:main()
