"""Check fresh Phase 2.8 artifacts against the pinned repository, without the companion."""

import gzip
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

if not __debug__:
    raise RuntimeError("Enable assertions")

gold = Path("docs/results/phase-2-8")
root = Path("build/phase28")


def read(path):
    return json.loads(path.read_text())


def xml(path):
    doc = ET.parse(path)
    for kind in ("error", "failure", "skipped"):
        assert not doc.findall(".//" + kind)
    cases = doc.findall(".//testcase")
    assert cases
    return [
        tuple(t.attrib[k] for k in ("name", "classname", "lineno", "sim_time_ns"))
        for t in cases
    ], [p.attrib for p in doc.findall(".//property")]


rebuilt = xml(root / "checks/results.xml")
assert rebuilt == xml(gold / "controller.xml")
print("Matched test, simulated time and seed", rebuilt)
facts = read(gold / "summary.json")
runs = {}
for line in Path(sys.argv[1]).read_text().splitlines():
    m = re.fullmatch(r"PASS (\S+) (\d+) (\d+) ([a-f0-9]{64})", line)
    if m:
        label, n, f, h = m.groups()
        assert label not in runs
        runs[label] = {"edges": int(n), "frames": int(f), "sha256": h}
assert runs == facts["trace_runs"] and len(runs) == 19
assert sum(t["edges"] for t in runs.values()) == 25029900
assert sum(t["frames"] for t in runs.values()) == 28754
print("Matched 19 native traces across 25029900 edges and 28754 frames")
files = list((root / "run").iterdir())
assert len(files) == 26
with zipfile.ZipFile(gold / "evidence.zip") as z:
    assert z.testzip() is None
    for f in files:

        def contents(data, suffix=f.suffix):
            return gzip.decompress(data) if suffix == ".gz" else data

        raw = contents(f.read_bytes())
        assert raw == contents(z.read("run/" + f.name)), f
        print(f.name, len(raw), hashlib.sha256(raw).hexdigest())
for name, d, count in [("mutations", "mutants", 14), ("synthesis", "synth", 2)]:
    built = read(root / d / "summary.json")
    assert built == read(gold / (name + ".json")) and len(built) == count
    print("Matched", count, name)
assert read(root / "run/sweep.json") == read(gold / "sweep.json")
for file in (
    root / "run/observed.csv",
    root / "model/controller.csv",
    gold / "observed.csv",
):
    csv = file.read_bytes()
    assert len(csv.splitlines()) == 1254
    assert (
        hashlib.sha256(csv).hexdigest()
        == "179f59554f80076b6d4c0d0fe9036403a3f6ec3858a06107541402a0f86d7cc4"
    )
print("PASS matrix, 26 run files and 1253 frames")
