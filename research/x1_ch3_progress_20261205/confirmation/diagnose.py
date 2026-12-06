"""Isolate regressions that only appeared when the matrix was expanded."""
from analyze import paired,write
from study_params import batch,receipt


if __name__=="__main__":
    tags=("D2_30","added_idle","added_hot")
    arms=("Drop9500","Pool64","Seed12","Check384","Check768")
    batch({a:tags for a in arms})
    rows=[paired(a,tag,"interaction_check") for a in arms for tag in tags]
    for a in ("Simplified","SearchBudget"):
        for tag in tags:
            if receipt(a,tag).exists():
                rows.append(paired(a,tag,"interaction_check"))
    write("diagnosis.csv",rows)
