"""Re-export to an empty temporary directory. Never edit the submitted solver."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import evidence as e
from evidence import ALG, ROOT, OUT, sha, data, dump

def main():
    assert __debug__
    with tempfile.TemporaryDirectory() as d:
        e.ALG=Path(d)/"algorithm"
        e.OUT=Path(d)/"results"
        e.ALG.mkdir()
        import check_inputs
        check_inputs.main()
        import vendor
        for s in ("prior_109.csv","control_links.csv","scope.json","build_sources.json"):
            assert (e.OUT/s).read_bytes()==(OUT/s).read_bytes(),s
        generated={p.relative_to(e.ALG) for p in e.ALG.rglob("*") if p.is_file()}
        expected={p.relative_to(ALG) for p in ALG.rglob("*") if p.suffix in (".py",".json")}
        wrappers={Path("__init__.py"),Path("algorithm.py")}
        assert generated==expected-wrappers and len(generated)==26
        for p in generated:assert (ALG/p).read_bytes()==(e.ALG/p).read_bytes(),p
        checks="".join(sha(ALG/p)+"  algorithm/"+p.as_posix()+"\n" for p in sorted(expected,key=lambda p:p.as_posix()))
        assert checks.encode()==(OUT/"checksum_algorithm.txt").read_bytes()
        assert sha(OUT/"checksum_algorithm.txt")=="535cb88a5e391e042ac725b7f0bddb85c1b2a36d09a7bb39b71e1d005af7acc1"
        info=dict(parent="1cfa0b39bf62c6b07d1a9cb2d17ded09e7ff0b11",input_sources=len(data(OUT/"build_sources.json")),
                  regenerated=sorted(p.as_posix() for p in generated),checked_in_wrappers=sorted(p.as_posix() for p in wrappers),
                  checksum_file_sha256=sha(OUT/"checksum_algorithm.txt"),total=len(expected))
        dump(OUT/"clean_export.json",info)
        print("Rebuilt",len(generated),"checked",len(expected))

if __name__=="__main__":main()
