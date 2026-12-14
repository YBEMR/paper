"""Resolve two cross-host search-input digest differences. No edits to either solver."""
from pathlib import Path
import sys, subprocess
sys.path.insert(0,str(Path(__file__).resolve().parent))
from run import target
from worker import *

def probe(tag):
    assert tag in ("heavy_8","four_mix_8")
    dest=OUT/"probe"
    dest.mkdir(exist_ok=True)
    f=dest/(tag+".json")
    if not f.exists():
        export=Observe.export
        def capture(self,checks):
            src,trace=export(self,checks)
            blob=encoded(src)
            assert digest(blob)==data(target("Core",tag,1))["source"]
            (dest/(tag+"_input.json")).write_bytes(blob)
            return src,trace
        Observe.export=capture
        with environment("Core") as env:
            env["reset_menu"]()
            with env["globals_for_solve"]():
                execute(env,tag,"researchCore",1,f)
    z=data(f)
    assert sha(dest/(tag+"_input.json"))==z["source"]
    for rep in range(1,4):
        v=data(target("Core",tag,rep))
        for key in ("source","trace","seeds","picks","joint_results","checks","event_peak_C","certificates","route","platform"):
            assert z[key]==v[key],(tag,rep,key)
        for key in ("case","jobs_hash","status","winner","plan","history","certificate"):
            assert z["delivery"][key]==v["delivery"][key],(tag,rep,key)

if __name__=="__main__":
    if len(sys.argv)>1:
        probe(sys.argv[1])
    else:
        for tag in ("heavy_8","four_mix_8"):
            subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",__file__,tag],check=True)
