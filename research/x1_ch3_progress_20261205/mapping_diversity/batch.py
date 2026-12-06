import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent
if __name__=="__main__":
    stage=sys.argv[1]
    spec=json.loads((HERE/"design.json").read_text())
    cases=spec["validation" if stage=="validation" else "discovery"]
    def run(cid):
        subprocess.run([sys.executable,"-X","utf8",str(HERE/"experiment.py"),cid,stage],check=True)
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        list(ex.map(run,cases))
