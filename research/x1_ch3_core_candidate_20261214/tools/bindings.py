"""Static equivalence checks plus actual isolated runtime bindings. No solver calls."""
import ast,sys,inspect,platform
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
sys.path.insert(0,str(ROOT))
from algorithm.algorithm import _worker
E=ALG/"engine"
st=[]

def tree(p,name):
    f=ast.parse(p.read_text("utf-8-sig"))
    for part in name.split("."):
        f=next(n for n in f.body if getattr(n,"name","")==part)
    return f

def match(original,fn,local,new=None,method="AST identity",adjust=None):
    x=tree(original,fn)
    if adjust:adjust(x)
    y=tree(E/local,new or fn)
    assert ast.dump(x)==ast.dump(y),(original,fn)
    st.append(dict(original=original.relative_to(ROOT.parent).as_posix(),original_function=fn,
                   candidate=local,function=new or fn,proof=method,ast_sha256=hashobj(ast.dump(y))))


def run():
    a=REF/'X1_all_experiment_archives_20261205/X1_ch3_joint_mapping_diagnostic'
    p=REF/'integrated_evaluation/platform_x1.py'
    f=REF/'four_task_tight/four.py'
    for file,name,names in (
        (a/'common.py','common.py','validate replay ledger'),
        (a/'profile_x1.py','profile_x1.py','thermal'),
        (a/'joint_plant.py','joint_plant.py','Plant JointPlant set_electrical'),
        (a/'retime.py','retime.py','retime retime_dp'),
        (a/'benchmark.py','benchmark.py','ref_fast'),
        (p,'platform_x1.py','jobs deadline_box assignment schedule_hash release_index average'),
        (f,'four.py','assignment frontier integer_pool menu average lower'),
        (REF/'four_task_tight/platform_four.py','platform_four.py','workload indices build'),
        (REF/'formal_energy/formal.py','formal.py','workload menu relax'),
        (REF/'deadline_quota/failure_certificate.py','failure_certificate.py','explain'),
        (REF/'comprehensive/capacity.py','capacity.py','witness'),
        (REF/'comprehensive/experiment.py','evaluate.py','ordered'),
        (REF/'mapping_diversity/policy.py','policy.py','signature screen choose potential'),
        (REF/'mapspace/search.py','maps.py','products matrix MapSearch'),
        (REF/'synthesis/routing.py','synthesis/routing.py','repeated_mix'),
        (REF/'compact/search.py','synthesis/routing.py','ForecastSearch RecipeRepresentatives FrozenRecipeRepresentatives compact_policy'),
        (REF/'formal_energy/multirank.py','multirank.py','rank_scenes'),
        (REF/'final_algorithm/algorithm.py','entry.py','delivery')):
        for name0 in names.split():match(file,name0,name)
    def integer(t):
        loop=next(z for z in t.body if isinstance(z,ast.For))
        assert ast.unparse(loop.body[0].test)=="analytic"
        loop.body=loop.body[0].orelse+loop.body[1:]
    match(p,"quotas","quota.py",method="Integer selects nonanalytic branch",adjust=integer)
    def allfour(t):
        loop=next(z for z in ast.walk(t) if isinstance(z,ast.For) and ast.unparse(z.target)=="e")
        loop.iter=ast.parse("range(lo,hi+1)",mode="eval").body
        enclosing=next(z for z in ast.walk(t) if isinstance(z,ast.For) and loop in z.body)
        dead=enclosing.body.pop(-2)
        assert ast.unparse(dead.targets[0])=="mid"
    match(f,"bounded_frontier","quota.py",method="Integer full feasible fourth range minus dead mid",adjust=allfour)
    def shorten(t):
        t.body=t.body[:next(i for i,v in enumerate(t.body) if ast.unparse(v).startswith("floors ="))]
    match(REF/'formal_energy/multirank.py','RankedPaths.__init__','multirank.py',method="short_init stops before floors",adjust=shorten)
    def forward(t):
        t.name="iter_until"
        assert "ordered_runs" in ast.unparse(t.body.pop(0))
        for n in ast.walk(t):
            if isinstance(n,ast.Name) and n.id=="pc": n.id="perf_counter"
    match(PREV/'variants/combo.py','forward_iter','multirank.py','RankedPaths.iter_until','counter removed and clock alias resolved',forward)
    def norm(t):
        t.args.args.pop()
        class Fixed(ast.NodeTransformer):
            def visit_If(self,n):
                if ast.unparse(n.test)=="mode == 1 and dt[i] > 1":return None
                if ast.unparse(n.test)=="mode == 2":return n.body
                return n
        Fixed().visit(t)
    match(PREV/'variants/thermal.py','testkernel','certification.py',method="mode=2 only",adjust=norm)
    def refine(t):
        cert=next(n for n in t.body if isinstance(n,ast.FunctionDef))
        start=next(i for i,n in enumerate(cert.body) if ast.unparse(n).startswith("der ="))
        cert.body[start:start+2]=ast.parse("h=dt/10000.\nhi=lo+.5*h*np.exp(h*np.linalg.norm(A,np.inf))*np.max(np.abs(A@z0[:8]+a))").body
        for n in ast.walk(t):
            if isinstance(n,ast.Call) and ast.unparse(n.func)=="matrices":n.func=ast.parse("cm.matrices",mode="eval").body
    match(a/"profile_x1.py","eval_plan","certification.py",method="norm substitution and explicit plant binding",adjust=refine)
    write(OUT/"source_equivalence.csv",st)
    e=_worker()
    import numpy,numba,scipy,quota,certification,multirank,maps,policy,retime,formal,common
    from synthesis import routing
    assert e.x.quotas is quota.quotas and e.four.bounded_frontier is quota.bounded_frontier
    assert e.x.retime is retime.retime and e.x.cm.evaluate is common.evaluate
    assert e.PROFILE=={k:data(REF/"final_algorithm/frozen_profile.json")[k] for k in e.PROFILE}
    assert e.PROFILE["max_checks"]==384 and e.PROFILE["capacities_ticks"]==[10000,9800,9500,9000,8500]
    assert e.x.REG["menu_per_pair"]==3
    for ff in ALG.rglob("*.py"):
        parsed=ast.parse(ff.read_bytes())
        for node in ast.walk(parsed):
            if isinstance(node,ast.Call):assert ast.unparse(node.func) not in ("exec","eval","patch","patch.object")
            if isinstance(node,(ast.Import,ast.ImportFrom)):
                assert not any(name in ast.unparse(node) for name in ("hybrid","variants.","recheck","unittest.mock","inspect"))
    bindings={}
    for fn in (e.records,e.solve_one,e.delivery,formal.solve_case,formal.rank_pairs,e.x.quotas,e.four.bounded_frontier,
               e.four.solve_records,routing.select,maps.products,policy.choose,policy.potential,common.evaluate,
               multirank.RankedPaths.iter_until,certification.evaluate,certification.testkernel,certification.eval_plan,
               retime.retime,retime.retime_dp):
        fun=getattr(fn,"py_func",fn); path=Path(inspect.getsourcefile(fun))
        bindings[fun.__module__+"."+fun.__qualname__]=dict(file=path.relative_to(ALG).as_posix(),
                  sha256=sha(path),line=inspect.getsourcelines(fun)[1])
    branches=collections.Counter()
    for c in data(ALG/"cases.json").values():
        counts=c["counts"]
        policy0,meta=routing.select(e.OFFICIAL_RULE,None,None,None,counts)
        name="pair" if len(counts)==2 else "additive" if meta["route"]=="direct" else "thermal"
        if name=="additive":
            assert policy0.max_checks==384 and policy0.first_window and policy0.linked and not policy0.spread
        else:
            assert policy0.screen.keywords["max_checks"]==384
        branches[name]+=1
    dump(OUT/"runtime.json",dict(runtime=dict(os=platform.system(),release=platform.release(),cpu=os.getenv("PROCESSOR_IDENTIFIER"),
         python=platform.python_version(),numpy=numpy.__version__,scipy=scipy.__version__,numba=numba.__version__,
         isolated=True,sites=False,threads=1),bindings=bindings,registered_routes=branches,profile=e.PROFILE))
    for t in ("heavy_8","four_mix_8"):
        row=next(r for r in rows(HY/"results/audit/search.csv") if r["tag"]==t and r["arm"]=="Core")
        expected=384 if t=="heavy_8" else 768
        assert int(row["matches"])==expected
        now=data(OUT/f"raw/Core_{t}_1.json")
        prior=data(next((HY/"results/raw").glob("*_Core_"+t+"_1.json")))
        assert prior["source"]==now["source"] and prior["trace"]==now["trace"]
        assert hashlib.sha256((HY/"results/inputs"/(now["source"]+".json")).read_bytes()).hexdigest()==now["source"]
    print("AST checks",len(st),"runtime bindings",len(bindings),"routes",branches)

if __name__=="__main__":run()
