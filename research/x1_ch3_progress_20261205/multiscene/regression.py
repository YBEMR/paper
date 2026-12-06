"""Compare lazy ranking to exhaustive products and frozen two-scene deliveries."""
import itertools
import json
import math
import sys
from functools import partial

from experiment import HERE, four, formal, np, read, x
from multirank import rank_scenes
import evaluate
from scipy.linalg import expm


def brute(menus, plant, initial, seconds, arm):
    pieces = []
    for menu in menus:
        rows = []
        for q in menu:
            p,b = evaluate.average(q)
            A = np.zeros((10,10))
            A[:8,:8] = (-plant.K+np.diag(plant.beta*b))/plant.C[:,None]
            A[:8,8] = p/plant.C
            A[9,:8] = plant.beta*b
            A[9,8] = p.sum()+.3
            rows.append((expm(A*seconds), A[9,8]*seconds,
                         max(np.linalg.solve(plant.K,p)[x.px.obs]) <= 45+1e-9))
        pieces.append(rows)
    results = []
    for path in itertools.product(*[range(len(m)) for m in menus]):
        z = np.r_[initial,1.,0.]
        reference = 0.
        for row,index in zip(pieces,path):
            M,c,ok = row[index]
            z = M@z
            reference += c
            if (arm=="CAuWS-based" and not ok) or (arm=="Niknafs-based" and max(z[x.px.obs])>45):
                break
        else:
            score = reference if arm in ("CAuWS-based","Reference") else z[9]
            results.append((round(float(score),10),*path))
    return sorted(results)


def main(cid):
    dim = "four" if cid=="mix_shift" else "two"
    frozen = read(HERE.parent/f"deadline_quota/results/{dim}/bounded/{cid}.json.gz")
    case = frozen["case"]
    formal.rank_pairs = rank_scenes
    if dim == "four":
        stream = four.solve_records(case["profile"],[case],deadline_bounds=True,methods=("Proposed",))
        r = next(stream)
        menu = lambda n: four.menu(n,case["deadline_ms"]*10,case["tail_ms"]*10,"central",True)
    else:
        r = formal.solve_case(case,("Proposed",),partial(formal.menu,deadline_bounds=True))
        menu = lambda n: formal.menu(n,case["deadline_ms"]*10,case["tail_ms"]*10,True,"E0",True)
    arm,old = r["methods"]["Proposed"],frozen["methods"]["Proposed"]
    ids = lambda a: [e["id"] for e in a["events"]]
    assert ids(arm)==ids(old) and arm["winner"]==old["winner"]
    assert r["jobs_hash"]==frozen["jobs_hash"]
    k=arm["winner"]
    assert abs(r["certificates"][k]["J"]-frozen["certificates"][k]["J"])<1e-7
    plant,_,ini,*_ = formal.setup(case)
    menus = []
    for n in case["counts"]:
        choices=menu(tuple(n))
        menus.append([choices[0],choices[len(choices)//2],choices[-1]])
    checks=[]
    for count in (3,4,8):
        ms = [(menus[i%2][:2] if count==8 else menus[i%2]) for i in range(count)]
        for method in ("Proposed","CAuWS-based","Niknafs-based","Reference"):
            got = list(rank_scenes(ms,plant,ini,case["scene_s"],method)[0])
            want = brute(ms,plant,ini,case["scene_s"],method)
            assert got==want, (cid,count,method,next(((a,b) for a,b in zip(got,want) if a!=b),None))
            checks.append(dict(length=count,method=method,examined=math.prod(map(len,ms)),returned=len(got)))
    (HERE/f"regression_{cid}.json").write_text(json.dumps(dict(case=cid,events=len(ids(arm)),winner=k,
           J=r["certificates"][k]["J"],jobs_hash=r["jobs_hash"],exhaustive=checks),indent=2)+"\n")


if __name__=="__main__":
    main(sys.argv[1])
