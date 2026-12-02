"""Fetch only byte-pinned diagnostic inputs and rebuild the original DP."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from time import perf_counter
from urllib.parse import quote
from urllib.request import urlopen

from archive import HERE, read, sha_file, write

RAW = "https://raw.githubusercontent.com/YBEMR/paper/"


def download(job):
    commit, source, digest, target, maximum = job
    if target.exists():
        if sha_file(target) != digest:
            raise ValueError(f"Existing file differs from pinned bytes: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".download")
    with urlopen(f"{RAW}{commit}/{quote(source)}", timeout=120) as reply, tmp.open("wb") as stream:
        total = 0
        while block := reply.read(1024 * 1024):
            total += len(block)
            if total > maximum:
                raise ValueError(f"File larger than pinned limit: {source}")
            stream.write(block)
    if sha_file(tmp) != digest:
        raise ValueError(f"Downloaded file differs from pinned bytes: {source}")
    tmp.replace(target)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources", type=Path)
    p.add_argument("runtime", type=Path)
    p.add_argument("work", type=Path)
    args = p.parse_args()
    start = perf_counter()
    bindings = read(HERE / "results/source_manifest.json")
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(download, [(r["commit"], r["path"], r["sha256"],
                                  getattr(args, r["area"])/r["destination"], r["bytes"])
                                 for r in bindings]))
        manifest = read(args.sources / "ch3_formal_energy_evaluation/config/runtime_layout.json")
        list(pool.map(download, [(r["commit"], r["path"], r["sha256"],
                                  args.runtime/r["area"]/r["destination"], 10_000_000)
                                 for r in manifest]))
    kernel = args.runtime/"transfer/driver/m6a_global_frequency_mapping"
    subprocess.run(["g++","-O3","-std=c++17","-ffp-contract=off","-fPIC","-shared",
                    "dp.cpp","-o","dp.so"], cwd=kernel, check=True)
    write(args.work / "acquisition.json", dict(seconds=perf_counter()-start, pinned_runtime_rows=len(manifest),
          pinned_source_rows=len(bindings), dp_binary_sha256=sha_file(kernel/"dp.so")))


if __name__ == "__main__":
    main()
