"""Validate a reduced check cap using the 109-case matrix."""
import json
import sys

from analyze import HERE,compare,grade,references,write


if __name__=="__main__":
    cap=int(sys.argv[1]) if len(sys.argv)>1 else 768
    assert cap in (384,768)
    arm=f"Check{cap}"
    refs=references()
    r=compare([arm],tuple(refs),"formal_and_thermal")
    panels={panel:grade([x for x in r if refs[x["tag"]][0]["panel"]==panel])
            for panel in ("formal","thermal","mixed_thermal","prior_holdout","new_holdout")}
    write(f"check{cap}_regression.csv",r)
    result=dict(arm=arm,panels=panels)
    (HERE/f"check{cap}_decision.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print(result,flush=True)
