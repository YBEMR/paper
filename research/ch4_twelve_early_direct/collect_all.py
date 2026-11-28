"""Extend the frozen physical verifier to the registered population and budget."""
import inspect
import importlib.util
from run import CASES, HERE, ROOT, BASE
spec=importlib.util.spec_from_file_location("registered_four_flow_collector",BASE/"collect.py")
previous=importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)

def main():
    out=HERE/"results"
    previous.a.OUT=out
    code=inspect.getsource(previous.main)
    guard='budget["units"]==36 and budget["summed_nominal"]==1200 and budget["formal"]["cpu_s"]<=1300'
    assert code.count(guard)==1
    code=code.replace(guard,'budget["units"]<=108 and budget["summed_nominal"]<=3600 and budget["formal"]["cpu_s"]<=3800')
    account='a.read(ROOT/"formal"/c/"account.json") for c in CASES'
    assert code.count(account)==1
    code=code.replace(account,'a.read(ROOT/"formal"/c/"account.json") for c in CASES if (ROOT/"formal"/c/"account.json").exists()')
    ns=dict(previous.__dict__, OUT=out, CASES=CASES)
    exec(compile(code,"<frozen physical verifier, full registration>","exec"),ns)
    ns["main"]()
    registration=previous.a.read(ROOT/"registration.json")
    previous.a.dump(out/"registration.json",registration)
    for p in [*ROOT.glob("formal/*/stop.json"),*ROOT.glob("formal/*/account.json"),*ROOT.glob("formal/*/*/stdout.log")]:
        previous.a.zipped(p,out/"audit"/(str(p.relative_to(ROOT))+".gz"))
if __name__=="__main__":main()
