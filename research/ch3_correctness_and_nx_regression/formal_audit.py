"""Isolated unit probes compiled from pinned P1 source, with source receipts."""
import ast
from collections import defaultdict
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
RULE = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf8"))
REPO = HERE.parents[1]
NT = "b95570f9ae5b0cdb26abcdf78701e12f1c644f40"
GEN = "85969e8ed78cbab4d693122819ebe866e0721bb7"
DP = "5b6c92468be980da4c679b123565698174eabdfb"
SIMPLIFIED = "research/ch3_center_only/simplified.py"
TRANSFER = "research/ch4_quota_transfer/transfer.py"
ROUTE = "research/ch4_early_direct_confirm/route.py"
MECHANISM = "research/m1_transient_thermal_quota_20261126/mechanism.py"
DIVERSE = "research/m1_transient_thermal_quota_20261126/search.py"
GENERATOR = "research/m1b_transient_thermal_quota_20261126/generator.py"
BUILDER = "research/m1e_thermal_quota_ablation/experiment.py"
SAMPLER = "research/m1e_thermal_quota_ablation/sampler.py"
RANKING = "research/m1d_thermal_safe_energy_selection/study.py"
RUNNER = "research/m1i_generalization/runner.py"
TIMING = "research/ch3_integrated_quality_v1/trial.py"
NOMINEES = "research/ch3_integrated_quality_v2/trial.py"
HOT_SELECT = "research/ch3_integrated_quality_v3/online.py"
DIRECT = "research/ch3_direct_thermal_final/cold_cell.py"
NATIVE_DP = "research/m6a_global_frequency_mapping/experiment.py"
RECEIPTS = {}
OBSERVED = {}

def source(rev, path):
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1")
    raw = subprocess.check_output(["git", "--no-lazy-fetch", "show", f"{rev}:{path}"], cwd=REPO, env=env)
    RECEIPTS[f"{rev}:{path}"] = sha256(raw).hexdigest()
    return raw.decode("utf8")

def extract(rev, path, name, **bindings):
    text = source(rev, path)
    body = ast.parse(text).body
    node = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == name)
    # P1 Chapter 4 wraps the same function using inspect.getsource.
    filename = str(HERE / f"<{rev[:8]}:{path}>")
    import linecache
    linecache.cache[filename] = (len(text), None, text.splitlines(keepends=True), filename)
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, "exec"), bindings)
    return bindings[name]

def freeze_receipts():
    for chap in ("chap3", "chap4"):
        for file in (SIMPLIFIED, DIRECT, TIMING, NOMINEES, HOT_SELECT,
                     "research/ch3_mapping_first_nested/paired.py",
                     "research/u2_adaptive_groups/common_u2.py"):
            source(RULE[chap], file)
    for rev, paths in (
        (RULE["chap3"], (".github/workflows/ch3-direct-thermal-final.yml",)),
        (RULE["chap4"], (TRANSFER, ROUTE, "research/ch4_quota_transfer/setup.py",
                         "research/ch4_twelve_early_direct/run.py")),
        (NT, (MECHANISM, DIVERSE, GENERATOR, BUILDER, SAMPLER, RANKING,
              "research/m1c_transient_thermal_quota_20261126/common.py")),
        (GEN, (RUNNER, "research/m1i_generalization/adapter.py")),
        (DP, (NATIVE_DP, "research/m6a_global_frequency_mapping/dp.cpp")),
    ):
        for f in paths:
            source(rev, f)

def expand_source(rev):
    cuts = extract(NT, GENERATOR, "cuts", np=np)
    gridpoints = extract(NT, GENERATOR, "gridpoints", np=np)
    sampler = extract(NT, SAMPLER, "synthesize", cuts=cuts, gridpoints=gridpoints, np=np)
    return extract(rev, SIMPLIFIED, "expand", groupby=groupby, clock=lambda:0, np=np,
        WINDOW=10000, digest=lambda cfg:sha256(cfg).hexdigest(),
        window_types=lambda c,j:(np.array([0,1]),1,1),
        load_planes=lambda *args:np.array([[.1,-.3,-.2],[.1,.3,.2]]),
        analytic_plane=lambda *a:np.array([1,2,3]), synthesize=sampler)

class ThermalFixture:
    windows = 2
    base = 2.0
    p = SimpleNamespace(horizon=23010)
    eng = SimpleNamespace(quota=lambda *a:(0,0))
    args = [None]*4+[np.array([7,7,7,7])]

    @staticmethod
    def candidates(j, parent):
        yield (0,0,0,0), bytes([j+1,j+2])
        yield (0,0,0,1), bytes([j+1,j+12])

    @staticmethod
    def extension(types, a,b,g,n,x,y):
        return bytes([2+x,4+y])

    @staticmethod
    def ledger(cfg, lo,right,width,final,moments):
        if cfg[-1]>=12:
            return (False,0,(),(),None,None,None,None,None,-3)
        posts = np.arange(len(cfg)) + 12001 + (7600 if final else 0)
        heat = np.full((int(np.ceil((right-lo)/width)), 2), 2. if final else 1.)
        return True,(11.25 if final else 4.75),(8207,7203),(1,0),None,None,posts,None,heat,987

    @staticmethod
    def propagate(temp, mean, dt):
        return temp + mean*dt

def state_fixture():
    return {"config":b"", "id":"start", "f":(0,0), "k":(0,0),
            "temperature":np.array([50.,41.]), "peak":50.}

class FrozenP1(unittest.TestCase):
    def test_ch3_and_ch4_multilayer_actual_expansion(self):
        for chapter, variants in (("chap3", ("A",)), ("chap4", ("A","B"))):
            for arm in variants:
                with self.subTest(chapter=chapter, arm=arm):
                    expand = expand_source(RULE[chapter])
                    if chapter == "chap4":
                        import inspect
                        make = extract(RULE[chapter],TRANSFER,"make",inspect=inspect)
                        expand = make(expand,arm,"light",record=lambda row:None,live=[0]*4)
                    c = ThermalFixture()
                    log = defaultdict(list)
                    parents = [state_fixture()]
                    for window in range(2):
                        # Same full prefix twice must only be retained once.
                        pool, complete = expand(c,window,[parents[0]]*2,"NT",0.,10.,log)
                        self.assertTrue(complete)
                        self.assertTrue(pool)
                        parents = [min(pool.values(),key=lambda s:s["config"])]
                        result=parents[0]
                        expected_temperature=50.+(1. if window==0 else 1.+2.*1.301)
                        self.assertAlmostEqual(result["temperature"][0],expected_temperature)
                        self.assertAlmostEqual(result["peak"],expected_temperature)
                        self.assertAlmostEqual(result["risk"],52. if window==0 else expected_temperature)
                        self.assertEqual(result["drain"], 12009 if window==0 else 19611)
                        self.assertAlmostEqual(result["energy"],4.75 if window==0 else 15.852)
                        self.assertEqual(result["f"], (8207,7203))
                        self.assertEqual(result["k"], (1,0))
                        self.assertEqual(result["slack"],987)
                    counts={k:sum(row[9]==k for row in log["actions"]) for k in ("duplicate","timing","valid")}
                    self.assertGreater(counts["duplicate"],0)
                    if arm=="B":
                        self.assertGreater(counts["timing"],0)
                    OBSERVED[f"{chapter}_{arm}"] = {k:result[k] for k in ("peak","risk","drain","energy","slack","f","k")} | counts

    def test_ranking_and_widening_direction(self):
        diverse = extract(NT,DIVERSE,"diverse")
        rank = extract(NT,RANKING,"ranking",diverse=diverse)
        def row(k,e,r,d,p):
            return dict(id=k,config=k.encode(),energy=e,risk=r,drain=d,peak=p)
        rows = [row("E",2.,90.,5500,81.),row("D",4.,95.,500,78.),
                row("R",8.,60.,9400,79.),row("B",5.,70.,1600,77.)]
        self.assertEqual([v["id"] for v in diverse(rows,False)],["E","D","R","B"])
        self.assertEqual([v["id"] for v in rank({r["id"]:r for r in rows},"safe_energy")],["D","B","R","E"])
        widths=[]
        def build(c,method,width,start,deadline,stage):
            widths.append(width)
            if width==4:
                return [dict(id=str(k),config=b"x",energy=2.,peak=78.) for k in range(12)]
            progress.update(complete=True,size=0)
            return []
        progress={}
        tick=iter(k/100 for k in range(1000))
        output={}
        run=extract(GEN,RUNNER,"timed_run",Path=Path,perf_counter=lambda: next(tick),
             builder=lambda m:(build,progress),e=SimpleNamespace(p1=SimpleNamespace(put=lambda p,r:output.update(r))))
        with TemporaryDirectory(dir=HERE) as tmp:
            c=SimpleNamespace(eng=SimpleNamespace(),label="unit",certify=lambda cfg:({"E35_J":2.},None))
            run(c,"NT",Path(tmp)/"trial",1.)
        self.assertEqual(widths,[4,8])
        self.assertEqual(len(output["records"]),8)
        self.assertEqual(output["stop"],"no_legal_pool")
        OBSERVED["widening"]={"widths":widths,"certificates_before_widening":8}

    def test_quota_legality_and_deadline_incumbent(self):
        cuts=extract(NT,GENERATOR,"cuts",np=np)
        grid=extract(NT,GENERATOR,"gridpoints",np=np)
        sample=extract(NT,SAMPLER,"synthesize",np=np,cuts=cuts,gridpoints=grid)
        planes=np.array([[.6,-.3,-.3],[0.,.46,.46]])
        selected=sample(planes,np.empty((0,3)),[(1,1)],np.arange(4)*0+1,
                        np.array([0.,-2.,1.]),3,3,4)
        self.assertEqual(selected[0],(1,1))
        self.assertEqual(len(selected),len(set(selected)))
        self.assertTrue(all(0<=x<=3 and 0<=y<=3 and max(planes@np.array([1,x,y]))<=1.3
                            for x,y in selected))
        strict=extract(RULE["chap3"],TIMING,"strict")
        best=extract(RULE["chap3"],TIMING,"best",strict=strict)
        def event(p,t,lo,hi,status="SAFE"):
            return dict(t=t,event="certificate",point=dict(plan=p,status=status,bounds=[lo,hi]))
        self.assertEqual(best([event("seed",1,9,10),event("hot",2,1,2,"HOT"),
            event("overlap",3,8.9,9.5),event("late",61,1,2)])["point"]["plan"],"seed")
        self.assertEqual(best([event("seed",1,9,10),event("strictly_better",59,7,8)])["point"]["plan"],
                         "strictly_better")
        for chapter in ("chap3","chap4"):
            choose=extract(RULE[chapter],NOMINEES,"representatives",frozen=SimpleNamespace(best=best))
            seeds,_=choose([event("seed",1,9,10),event("same_map",2,9.1,10.1),event("other",3,11,12)],
                           55,lambda k:0 if k!="other" else 1)
            self.assertEqual([s["point"]["plan"] for s in seeds],["seed","other"])
        reserve=extract(RULE["chap4"],ROUTE,"reserve")
        proposals=[{"point":e["point"]} for e in (event("seed",1,9,10),event("alt",2,10,11),event("hot",3,1,2,"HOT"))]
        self.assertEqual([s["point"]["plan"] for s in reserve(proposals,"seed",lambda k:k)],["alt","hot"])
        OBSERVED["quota"] = selected

if __name__ == "__main__":
    freeze_receipts()
    res = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FrozenP1))
    if not res.wasSuccessful():
        raise SystemExit(1)
    from platform import python_version
    out=HERE/"results"
    out.mkdir(exist_ok=True)
    (out/"formal_unit_evidence.json").write_text(json.dumps(dict(tests=res.testsRun,python=python_version(),
        source_sha256=RECEIPTS,observed=OBSERVED),indent=2,default=lambda v:v.item())+"\n",encoding="utf8",newline="\n")
