"""Read the small registered input and audit subtrees of the frozen Chapter 3 experiment."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PATH = "research/ch3_formal_load_evaluation"
FREEZE = "4d7ed79be863519354ce6f59e46819478e23d740"
PUBLISHED = "5c702d0ef8fc1526b930422548fcf7f26ac76316"
REFERENCE = REPO/".ch3-load-reference"
FILES = ("load_adapter.py","load_gate.py","generate_inputs.py","config/load_input_gate.json",
         "config/load_physics.json","config/load_runtime.json")


def materialize():
    def git(*args):
        return subprocess.check_output(["git","-C",str(REPO),*args])
    inputs = git("ls-tree","-r","--name-only",FREEZE,"--",PATH+"/inputs").decode().splitlines()
    paths = list(dict.fromkeys([f"{PATH}/{name}" for name in FILES]+inputs))
    assert len([p for p in inputs if p.endswith(".csv") and "/inputs/inputs/" in p])==39
    index = {}
    for p in paths:
        rel = p.removeprefix(PATH+"/")
        original = git("show",f"{FREEZE}:{p}")
        released = git("show",f"{PUBLISHED}:{p}")
        assert original==released,rel
        target=REFERENCE/rel
        if target.exists():
            assert target.read_bytes()==original,rel
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(original)
        index[rel]=hashlib.sha256(original).hexdigest()
    manifest = dict(source=FREEZE,published=PUBLISHED,files=index)
    result=json.dumps(manifest,indent=2,sort_keys=True)+"\n"
    recorded=HERE/"config/references.json"
    if recorded.exists():
        assert recorded.read_text(encoding="utf8")==result
    else:
        recorded.parent.mkdir(parents=True,exist_ok=True)
        recorded.write_bytes(result.encode())
    print(f"Verified and exposed {len(index)} frozen reference files")


if __name__=="__main__":
    materialize()
