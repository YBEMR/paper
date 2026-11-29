"""Repeat the published runtime audit while keeping its frozen evidence immutable."""
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/"ch3_formal_energy_evaluation"
sys.path.insert(0,str(OLD))
import audit_runtime

def main():
    wall = time.perf_counter()
    cpu = time.process_time()
    layout = subprocess.run(
        [sys.executable,str(OLD/"runtime_layout.py"),"verify",os.environ["FAST_SCRATCH"],os.environ["TRANSFER_ROOT"]],
        capture_output=True,text=True,check=True)
    report = HERE/"config/ablation_runtime.json"
    source = inspect.getsource(audit_runtime.main)
    destination = '(HERE/"config/runtime_audit.json").write_text('
    assert source.count(destination)==1
    scope = dict(audit_runtime.__dict__, report_destination=report)
    exec(compile(source.replace(destination,'report_destination.write_text('),
                 "<frozen audit with new output path>","exec"),scope)
    scope["main"]()
    old = json.loads((OLD/"config/runtime_audit.json").read_bytes())
    new = json.loads(report.read_bytes())
    keys = ["python","executable","platform","allowed","selected_cores","env","software","driver_sha256","runtime"]
    matches = {k:old[k]==new[k] for k in keys}
    def identity(entries):
        return {e["role"]:(e["sha256"],e["expected_blob"]) for e in entries}
    matches["source_objects"]=identity(old["source_objects"])==identity(new["source_objects"])
    def cpuid(info):
        keys = ("vendor_id", "cpu family", "model", "model name", "stepping","microcode", "flags")
        values = {a.strip():b.strip() for a,b in (line.split(":",1) for line in info.splitlines() if ":" in line)}
        return {k:values[k] for k in keys if k in values}
    matches["cpu_identity"]=cpuid(old["cpuinfo"])==cpuid(new["cpuinfo"])
    new["comparison"] = dict(matches=matches,passed=all(matches.values()),layout=layout.stdout.strip(),
                             wall_s=time.perf_counter()-wall,cpu_s=time.process_time()-cpu)
    report.write_text(json.dumps(new,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(matches))

if __name__=="__main__":
    main()
