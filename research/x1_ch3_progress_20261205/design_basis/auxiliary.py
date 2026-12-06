"""Build proxy, integer-quota and exact micro-case data in isolated workers."""
from pathlib import Path
import subprocess
import sys

from runner import OUT


JOBS={"proxy":("D1_25","PHHI@49.6","four_mix_8"),
      "micro":("D1_25","PHHI"),
      "exact_quota":("D1_25","ratio6_new","same_flow_22","four_mix_8")}


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    for script,tags in JOBS.items():
        prefix=script.removeprefix("exact_")
        for tag in tags:
            path=OUT/f"{prefix}_{tag}.json"
            if not path.exists():
                command=[sys.executable,"-X","utf8",str(Path(__file__).with_name(script+".py")),tag]
                path.write_bytes(subprocess.check_output(command))
