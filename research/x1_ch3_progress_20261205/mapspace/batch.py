import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
if __name__=="__main__":
    stage=sys.argv[1]
    cases=json.loads((HERE/"design.json").read_text())[stage]
    def run(cid):
        subprocess.run([sys.executable,"-X","utf8",str(HERE/"trials.py"),cid,stage],check=True)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:list(pool.map(run,cases))
