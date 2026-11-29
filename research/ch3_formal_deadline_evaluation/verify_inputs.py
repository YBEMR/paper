"""Compare every registered request to its historical Git blob using integer ticks."""
import csv
import hashlib
import json
import subprocess
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCE = "b7998513e9712775dfe8e26723ff00dd37eac2d9"
REG = "research/ch4_independent_final/registration"
LEVELS = (200, 300, 400)


def blob(path):
    return subprocess.check_output(["git", "-C", str(REPO), "show", f"{SOURCE}:{REG}/{path}"])


def decode(raw):
    return list(csv.DictReader(raw.decode("utf8").splitlines()))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    wall, cpu = time.perf_counter(), time.process_time()
    originals = json.loads(blob("cases.json"))["cases"]
    cases = json.loads((HERE / "inputs/cases.json").read_bytes())["cases"]
    lookup = {(o["id"], o["deadline_ms"]): o for o in cases}
    assert len(lookup) == len(cases) == 36 and len(originals) == 12
    report = []
    for base in originals:
        data = blob("inputs/" + base["input"])
        assert sha(data) == base["input_sha256"]
        source = decode(data)
        hashes, fractional = {}, 0
        for duration in LEVELS:
            o = lookup[base["id"], duration]
            assert all(o[k] == base[k] for k in ("id","index","word","ambient","requests","windows",
                                                 "group","light","heavy","over_1280"))
            assert o["ambient"] == 35 and o["tail_ms"] == 401
            assert o["horizon_ticks"] == 10000 * base["windows"] + 4010
            raw = (HERE / "inputs/inputs" / o["input"]).read_bytes()
            expected = decode(raw)
            assert len(expected) == len(source) == base["requests"] and sha(raw) == o["input_sha256"]
            if duration == 300:
                assert raw == data
            hashes[duration] = sha(raw)
            fractional = 0
            for old, new in zip(source, expected, strict=True):
                assert list(old) == list(new)
                assert all(old[k] == new[k] for k in old if k not in ("deadline_ms","deadline_tick"))
                release = Fraction(old["release_ms"])
                deadline = Fraction(new["deadline_ms"])
                fractional += int((10 * release).denominator != 1)
                assert deadline == release + duration
                assert int(new["release_tick"]) == -( (-10 * release.numerator) // release.denominator )
                assert int(new["deadline_tick"]) == (10 * deadline.numerator) // deadline.denominator
                assert int(new["deadline_tick"]) == int(old["deadline_tick"]) + (duration-300)*10
        report.append(dict(flow=base["id"], requests=base["requests"], nonintegral_release_ticks=fractional,
                           original_sha256=sha(data), input_sha256=hashes))
    result = dict(passed=True, historical_source=SOURCE, registrations=36, distinct_flows=12,
                  registered_request_rows=sum(r["requests"] for r in report)*3, byte_identical_300ms=12,
                  cpu_s=time.process_time()-cpu, wall_s=time.perf_counter()-wall, flows=report)
    (HERE/"config/input_verification.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print({k: v for k, v in result.items() if k not in ("flows","historical_source")})


if __name__ == "__main__":
    main()
