"""Create untouched two-task reference schedules for the new 25 ms validation streams."""
from tight import CFG,save,f

def main():
    for v in CFG["holdouts"]:
        case=dict(v,plant=CFG["plant"],history_period=2600,scene_s=5,tail_ms=40,
                  deadline_ms=25,entry_clock="history_pair",suite="tight_holdout")
        r=f.solve_case(case,CFG["methods"])
        assert r["methods"]["Proposed"]["winner"] and r["methods"]["CAuWS+joint"]["winner"]
        save("control_"+case["id"],r)
        print(case["id"],"reference complete",flush=True)
if __name__=="__main__":main()
