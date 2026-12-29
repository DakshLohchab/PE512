"""Generate the original reference CSV without newline or encoding conversions."""

import csv
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "build/phase24/lane.csv"
DIGEST = "1fc59654455d8c13a748b5819f630231e1628280e133d56111f8339a96a600ec"


def checked_cases():
    if not __debug__ or sys.version_info[:2] not in ((3, 11), (3, 12)):
        raise RuntimeError("Use Python 3.11/3.12 with assertions on")
    digest = hashlib.sha256(CSV.read_bytes()).hexdigest()
    assert digest == DIGEST, digest
    cases = {}
    with CSV.open(newline="", encoding="ascii") as source:
        for row in csv.DictReader(source):
            group = cases.setdefault(row["case"], [])
            assert int(row["edge"]) == len(group) + 1
            group.append(
                {k: v if k in ("case", "action") else int(v) for k, v in row.items()}
            )
    assert len(cases) == 20 and sum(map(len, cases.values())) == 1328
    return cases


if __name__ == "__main__":
    CSV.parent.mkdir(parents=True, exist_ok=True)
    with CSV.open("wb") as output:
        subprocess.run(
            [sys.executable, "verification/vectors/lane_cases.py"],
            cwd=ROOT,
            stdout=output,
            timeout=60,
            check=True,
        )
    checked_cases()
    print("PASS: 20 cases, 1328 rows", DIGEST)
