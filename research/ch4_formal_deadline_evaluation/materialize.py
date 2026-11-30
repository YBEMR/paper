"""Read the immutable request tables and audits for the frozen Chapter 3 deadline experiment."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PATH = "research/ch3_formal_deadline_evaluation"
FREEZE = "c6e3a232af47a28d51c1771c01084268c578df83"
PUBLISHED = "92c2e22bb33481d6c36cdc6fe40a0b5ae51826ea"
INPUT_FREEZE = "a683b105f4e4b62d1a281b06633039a74fbd25ee"
REFERENCE = REPO/".ch3-deadline-reference"
FILES = ("deadline_adapter.py","deadline_gate.py","期限适配与物理核验.md",
         "config/deadline_input_gate.json","config/frozen_time_literals.csv","config/diagnostic_profiles.csv")


def materialize():
    def git(*args):
        return subprocess.check_output(["git","-C",str(REPO),*args])
    inputs = git("ls-tree","-r","--name-only",FREEZE,"--",PATH+"/inputs").decode().splitlines()
    paths = list(dict.fromkeys([f"{PATH}/{name}" for name in FILES]+inputs))
    assert len([p for p in inputs if "/inputs/inputs/" in p])==40
    index = {}
    for p in paths:
        rel = p.removeprefix(PATH+"/")
        original = git("show",f"{FREEZE}:{p}")
        released = git("show",f"{PUBLISHED}:{p}")
        assert original==released,rel
        if p in inputs:
            assert original==git("show",f"{INPUT_FREEZE}:{p}"),rel
        target=REFERENCE/rel
        if target.exists():
            assert target.read_bytes()==original,rel
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(original)
        index[rel]=hashlib.sha256(original).hexdigest()
    manifest = dict(source=FREEZE,published=PUBLISHED,input_freeze=INPUT_FREEZE,files=index)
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
