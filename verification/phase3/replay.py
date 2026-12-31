"""Fast review path on a clean ZIP extraction. Supply inputs alone to the RTL."""

import gzip
import json
import lzma
import os
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import peers
import races
from sim import OUT, ROOT, digest, pack, save, window

evidence = Path("docs/results/phase-3")


def replay(label):
    s = json.loads((evidence / (label + ".json")).read_text())
    base = Path("captures")
    for suffix in ("drive", "pins"):
        name = f"{label}.{suffix}.gz"
        shutil.copyfile(base / name, ROOT / name)
    pins = gzip.decompress((ROOT / f"{label}.pins.gz").read_bytes())
    assert digest(pins) == s["pin_sha"]
    n = len(pins) // 5
    raw = bytearray(b"\x00\x00\x03\x00" * n)
    raw[0::4], raw[1::4] = pins[0::5], pins[1::5]
    raw[2], raw[6] = 6, 2  # first edge with cold, two reset edges
    trace = subprocess.run(
        [ROOT / "native/Vcontroller_fixture"],
        input=raw,
        check=True,
        stdout=subprocess.PIPE,
        timeout=300,
    ).stdout
    assert len(trace) == n * 112
    for k in range(3):
        actual = trace[12 + k :: 112]
        expected = pins[2 + k :: 5]
        if actual != expected:
            e = 1 + next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
            save(
                "replay-first",
                dict(
                    edge=e,
                    **window("trace", trace, 112, e),
                    **window("pins", pins, 5, e),
                ),
            )
            raise AssertionError((label, k, e))
    assert digest(memoryview(trace)[: 112 * s["cutoff"]]) == s["prefix"], label
    if label == "long":
        assert (
            digest(trace)
            == "21ba195f8d2b2fb4f2a4ebced8a021fb64c56c02296a529329e77de4c5c8b880"
        )
    kept = memoryview(trace)[112 * (s["run_cycle"] - 1) : 112 * s["halt_cycle"]]
    with lzma.open(base / f"{label}.state.xz") as f:
        assert f.read() == kept
    with lzma.open(base / f"{label}.probe.xz") as f:
        assert digest(f.read()) == s["probe_sha"]
    pack(
        ROOT / f"{label}.state.gz",
        memoryview(trace)[112 * (s["run_cycle"] - 1) : 112 * s["halt_cycle"]],
    )
    del kept, trace
    save(label, s)
    peers.verify(label)
    assert (OUT / f"{label}-wires.json").read_bytes() == (
        evidence / f"{label}-wires.json"
    ).read_bytes()
    assert gzip.decompress(
        (ROOT / f"{label}.events.gz").read_bytes()
    ) == gzip.decompress((base / f"{label}.events.gz").read_bytes())
    print("PASS clean native", label, n, s["prefix"])


if __name__ == "__main__":
    import sys

    labels = sorted(p.name[:-8] for p in Path("captures").glob("*.pins.gz"))
    if len(sys.argv) == 1:
        assert len(labels) == 18
        # Disjoint files per trial. One worker is sufficient on smaller machines.
        with ProcessPoolExecutor(
            max_workers=int(os.environ.get("PE512_JOBS", "2"))
        ) as workers:
            list(workers.map(replay, labels))
        races.drain()
        for name in ("races.json", "negatives.json", "drain.vcd", "E502.vcd"):
            assert (OUT / name).read_bytes() == (evidence / name).read_bytes()
    else:
        for label in sys.argv[1:]:
            replay(label)
