"""Separate Windows process-family accounting for registration and offline audits."""
import json,os,subprocess,sys,time
from pathlib import Path
import win32api,win32job
here=Path(__file__).resolve().parent
label=sys.argv[1]
out=here/"resources"/(label+".json")
out.parent.mkdir(exist_ok=True)
assert not out.exists()
job=win32job.CreateJobObject(None,"ch4-independent-"+str(os.getpid()))
win32job.AssignProcessToJobObject(job,win32api.GetCurrentProcess())
start=time.perf_counter()
code=subprocess.call(sys.argv[2:])
info=win32job.QueryInformationJobObject(job,win32job.JobObjectBasicAccountingInformation)
def seconds(v):
    return v.total_seconds() if hasattr(v,"total_seconds") else float(v)/1e7
data=dict(stage=label,exit=code,wall_s=time.perf_counter()-start,processes=info["TotalProcesses"],
          cpu_s=seconds(info["TotalUserTime"])+seconds(info["TotalKernelTime"]))
out.write_bytes((json.dumps(data,indent=1)+"\n").encode())
print(data,flush=True)
raise SystemExit(code)
