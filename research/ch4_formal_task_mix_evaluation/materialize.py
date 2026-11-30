"""Read the immutable request and slot tables from the frozen Chapter 3 task mix experiment."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PATH = "research/ch3_formal_task_mix_evaluation"
FREEZE = "b1be25a65743ae05f1315bab364d990733705d11"
PUBLISHED = "c9bbaf8c50306e01bd648610bdc446bd639d111b"
INPUT_FREEZE = "c02cb8ce605f844657ac3cef624a874f33259806"
REFERENCE = REPO/".ch3-mix-reference"
FILES = ("mix_adapter.py","mix_gate.py","config/order_audit.json","config/mix_input_gate.json",
         "config/mix_physics.json","config/mix_runtime.json","config/diagnostic_profiles.csv")


def materialize():
    def git(*args):
        return subprocess.check_output(["git","-C",str(REPO),*args])
    inputs = git("ls-tree","-r","--name-only",FREEZE,"--",PATH+"/inputs").decode().splitlines()
    paths = list(dict.fromkeys([f"{PATH}/{name}" for name in FILES]+inputs))
    assert len([p for p in inputs if "/inputs/inputs/" in p])==40
    assert len([p for p in inputs if "/inputs/slots/" in p])==36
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
