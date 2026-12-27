"""Generate under build/ using isolated copies of the unchanged reference packages."""

import csv
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "pe512_fifo_xfer"
CSV = BUILD / "fifo_xfer.csv"
SHA256 = "246a1990c018ec859a753791c2ba4f92777e8bb533abf58d5bab2489636c70d7"


def checked_rows(path):
    if not __debug__ or sys.version_info[:2] not in ((3, 11), (3, 12)):
        raise RuntimeError("Use Python 3.11 or 3.12 with assertions enabled")
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
        assert len(reader.fieldnames) == 22
        fields = reader.fieldnames[1:7]
    assert [int(r["case"]) for r in rows] == list(range(1, 401))
    assert len({tuple(r[k] for k in fields) for r in rows}) == 400
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == SHA256, f"Unexpected raw CSV SHA-256 {digest}"
    return rows


def prepare():
    BUILD.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=BUILD) as directory:
        work = Path(directory)
        for package in ("pe512", "tests"):
            shutil.copytree(
                ROOT / package,
                work / package,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        subprocess.run(
            [
                sys.executable,
                "-I",
                Path(__file__).with_name("make_vectors.py").resolve(),
            ],
            cwd=work,
            check=True,
            timeout=60,
        )
        candidate = work / CSV.name
        checked_rows(candidate)
        candidate.replace(CSV)
    print(f"PASS: 400 unique tuples, IDs 1..400, 22 columns, SHA-256 {SHA256}")


if __name__ == "__main__":
    prepare()
