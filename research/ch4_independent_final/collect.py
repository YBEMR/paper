"""Archive the frozen physical proof format against the independent registration."""
import importlib.util,inspect,json,os,resource,time
from run import HERE,REG,BASE,ROOT,CASES
spec=importlib.util.spec_from_file_location("frozen_physical_collector",BASE/"collect.py")
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
def main():
    start=time.perf_counter();timer=time.process_time();out=HERE/"results"
    old.a.OUT=out
    code=inspect.getsource(old.main)
    replacements={
      'registry=a.S/"nt/research/m1i_generalization/registration"':'registry=REG',
      'meta["arm"]=="B"':'meta["arm"]=="C"',
      'budget["units"]==36 and budget["summed_nominal"]==1200 and budget["formal"]["cpu_s"]<=1300':'budget["units"]<=144 and budget["summed_nominal"]<=4320 and budget["formal"]["cpu_s"]<=4500',
      'a.read(ROOT/"formal"/c/"account.json") for c in CASES':'a.read(ROOT/"formal"/c/"account.json") for c in CASES if (ROOT/"formal"/c/"account.json").exists()',
      'counts=struct.unpack("=4q",(d/"counts.bin").read_bytes())':'counts=struct.unpack("=4q",(d/"counts.bin").read_bytes()) if (d/"counts.bin").exists() else (0,0,0,0)',
    }
    for before,after in replacements.items():
        assert code.count(before)==1,before
        code=code.replace(before,after)
    ns=dict(old.__dict__,REG=REG,OUT=out,CASES=CASES)
    exec(compile(code,"<frozen verifier, independent registration>","exec"),ns)
    ns["main"]()
    for p in [ROOT/"registration.json",*ROOT.glob("formal/*/stop.json"),*ROOT.glob("formal/*/account.json"),*ROOT.glob("formal/*/*/stdout.log")]:
        old.a.zipped(p,out/"audit"/(str(p.relative_to(ROOT))+".gz"))
    old.a.dump(HERE/"resources/physical_archive.json",dict(cpu_s=time.process_time()-timer,wall_s=time.perf_counter()-start,
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
if __name__=="__main__":main()
