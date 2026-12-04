"""Compress detailed tables and record exact publication checksums."""

from collections import defaultdict
import csv
import gzip
import hashlib
import io

from replay_pool import HERE


OUT = HERE/"results"
TABLES = ("pool_manifest","replay","window_risk","witness_temperatures")


def compress():
    for name in TABLES:
        buffers = defaultdict(lambda: io.StringIO(newline=""))
        writers = {}
        with (OUT/(name+".csv")).open(encoding="utf-8",newline="") as source:
            reader = csv.DictReader(source)
            for row in reader:
                group = row["case"] if name in ("pool_manifest","witness_temperatures") else row["model"]
                if group not in writers:
                    writers[group] = csv.DictWriter(buffers[group],reader.fieldnames,lineterminator="\n")
                    writers[group].writeheader()
                writers[group].writerow(row)
        folder = OUT/"details"/name
        folder.mkdir(parents=True,exist_ok=True)
        for group,buffer in sorted(buffers.items()):
            body = buffer.getvalue().encode("utf-8")
            (folder/(group+".csv.gz")).write_bytes(gzip.compress(body,mtime=0))


def hashes():
    files = [p for p in HERE.iterdir() if p.is_file() and p.suffix in (".py",".md",".json",".csv")]
    files.extend(p for p in OUT.iterdir() if p.is_file() and p.stem not in TABLES)
    for folder in ("details","figures"):
        files.extend(p for p in (OUT/folder).rglob("*") if p.is_file())
    lines = [hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.relative_to(HERE).as_posix()
             for p in sorted(files)]
    (HERE/"SHA256SUMS").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    compress()
    hashes()
