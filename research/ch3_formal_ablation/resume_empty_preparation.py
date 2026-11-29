"""Resume an issued batch left strictly before its first successful guard or cell."""
import inspect
import json
import os
from pathlib import Path
import sys
import time

import run_ablation as frozen

EXPECTED="e632424bc04dba957ce505c2dee7a353f715e8b0"


def main():
    assert sys.argv[1:]==["formal","--freeze",EXPECTED]
    root=frozen.old.BASE
    frozen.check_freeze(EXPECTED)
    assert not (root/"formal").exists() and not (root/"formal_account.json").exists()
    assert not (root/"preparation_account.json").exists()
    assert (root/"issued.lock").is_file() and (root/"issued.lock").stat().st_size==0
    assert not (root/"guards/passed.json").exists()
    assert not list((root/"guards").rglob("receipt.json"))
    assert not list((root/"preparation").iterdir())
    assert (root/"supervision/startup_issue.txt").is_file()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal() or int(proc.name)==os.getpid():
            continue
        try:
            args=(proc/"cmdline").read_bytes().split(b"\0")
        except (OSError,PermissionError):
            continue
        assert not (any(a.endswith(b"/run_ablation.py") for a in args) and b"formal" in args),proc.name
    archive=root/"supervision"/"failed_preparation"
    archive.mkdir(exist_ok=False)
    for name in ("guards","preparation"):
        (root/name).rename(archive/name)
    record=dict(source=EXPECTED,issued_lock_ns=(root/"issued.lock").stat().st_mtime_ns,
                start_recovery_ns=time.time_ns(),formal_directories_before=0,receipts_before=0,
                initial_exit=1,guard="wall",failure='control.preflight: assert r["wall"] < wall+.2',
                process_tree="startup_issue.txt",failed_cpu_exact_s=None,solver_calls=0,
                note="Independent observer had been a child of the supervisor. The observer exited and the frozen wall test rejected its elapsed time.")
    (archive/"receipt.json").write_text(json.dumps(record,indent=2)+"\n")
    src=inspect.getsource(frozen.main)
    original='        (base/"issued.lock").touch(exist_ok=False)'
    resumed='        assert (base/"issued.lock").stat().st_mtime_ns == initial_lock_ns'
    assert src.count(original)==1
    ns=dict(frozen.__dict__, initial_lock_ns=record["issued_lock_ns"])
    exec(compile(src.replace(original,resumed),"<same unstarted batch, preserve the existing issuance>","exec"),ns)
    ns["main"]()


if __name__=="__main__":
    main()

