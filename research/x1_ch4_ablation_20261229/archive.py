"""Pack both passes and audit all successful schedules with the frozen independent reviewer."""
from pathlib import Path
import sys,os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bindings import BASE,source,once,ARMS

assert os.environ["ARCHIVE"] and os.environ["TABLES"]
def use(path, code):
    exec(compile(code,str(path),"exec"),{"__name__":"__main__","__file__":str(path)})

if __name__=="__main__":
    archive=BASE/"bundle.py"
    code=source(archive,"65cfdc2f19376db917f9fde777d56fd246ea606410eca1bb555d2d005809d2cd")
    # The packer takes its methods and order from protocol. Update its printed count.
    if sys.argv[1:] == ["pack"]:
        use(archive,once(code,"x 2 methods","x 4 methods").replace("pack(Path(sys.argv[1]))",'pack(Path(os.environ["WORK"]))'))
    elif sys.argv[1:] == ["verify"]:
        source(Path(os.environ["EXACT_ROOT"])/"research/x1_ch3_simplified_candidate_20261217/pilot/review.py",
               "4b736f0aa6e664820b8c7b320a163e97a13d128b6847a7c96bd31c704154470b")
        import bundle
        assert bundle.ARMS==ARMS
        check=BASE/"verify.py"
        # Define audit() in the main module so it is picklable by the worker pool.
        __file__=str(check)
        exec(compile(source(check,"67aedc65d7faf5e05f7a46d2daad64a07a1e702cd48253d9d4cb4d81c914879a"),
                     __file__,"exec"),globals())
    else:
        raise SystemExit("choose pack or verify")
