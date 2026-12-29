"""Raw-pin replay and independent decoding of the native Icarus trace."""

import csv
import gzip
import json
import subprocess
from functools import cache

from pe512.chip import Chip
from pe512.host import Bus
from pe512.spec import PAD, base, xfer

FIELDS = [
    "flags",
    "word",
    "slot",
    "commit",
    "attempt",
    "offered",
    "polled",
    "pulled",
    "pushed",
    "rx_data",
    "credit",
    "pop",
    "mem_en",
    "addr",
    "successor",
    "words",
    "writes",
    "events",
    "pull",
    "push",
    "active",
    "count",
    "uo",
    "reply",
    "pending",
    "error",
    "tx_counts",
    "rx_counts",
    "out",
    "oe",
    "pc",
    "osr",
    "isr",
]
PRELOAD = (0x1111, 0x2222, 0x3333, 0x4444)


def pack(values, width):
    return sum(int(value) << (i * width) for i, value in enumerate(values))


def setup(c, mask=0):
    return [
        mask,
        *[
            pack((c.cfg[base(i) + j] for i in range(4)), w)
            for j, w in ((0, 16), (2, 16), (1, 5))
        ],
        pack(c.owner[5:], 3),
        c.cfg[2],
        c.cfg[3],
    ]


def stimulus(ui=4, pad=0, run=False, seed=False, irq=0, rst=True, ena=True):
    return ui | pad << 8 | irq << 16 | seed << 17 | run << 18 | ena << 19 | rst << 20


def serial_prefix(case):
    prefix = []
    bus = Bus(
        Chip(), observer=lambda c, p, b: prefix.append(stimulus(c.s1, seed=case == 4))
    )
    bus.half = 15
    if case == 4:
        bus.raw(0)
    if case in (6, 7):
        for w in PRELOAD:
            bus.raw(xfer(0, 0, 0, w, False))
        bus.raw(0)
        prefix.append(stimulus(run=True))
    return prefix


def run(path, config, image, stim):
    assert len(image) == 512
    (path / "image.hex").write_text("".join(f"{w:04x}\n" for w in image))
    (path / "stim.hex").write_text(
        " ".join(f"{v:x}" for v in config)
        + f" {len(stim)}\n"
        + "".join(f"{v:x}\n" for v in stim)
    )
    result = subprocess.run(
        ["vvp", "dut.vvp"],
        cwd=path,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if result.returncode or f"PASS replay rows={len(stim)}" not in result.stdout:
        raise AssertionError(result.stdout + result.stderr)
    with (path / "trace.txt").open() as stream:
        for i in range(len(stim)):
            values = next(stream).split()
            # The unqualified SRAM output may contain X before its first read.
            if values[2] == "0":
                values[15] = "0"
            yield dict(zip(FIELDS, (int(v, 16) for v in values), strict=True))
        assert not stream.read()


def request(row):
    return row["word"] if row["flags"] & 4 else -1 if row["flags"] & 8 else -2


def check(path, label, n, expected, got):
    for k, value in expected.items():
        if got[k] != value:
            message = f"{label} E{n} {k} expected={value} observed={got[k]}"
            (path / "first.json").write_text(
                json.dumps(
                    {"message": message, "expected": expected, "got": got}, indent=2
                )
            )
            raise AssertionError(message)


def shifted(trace, start, half, bits):
    # Bus.raw samples after driving MOSI three quanta before each rising edge.
    value = 0
    for j in range(bits):
        q = start + 16 + 2 * half * j - 3
        value = value * 2 + (trace[q // 2 - 1]["uo"] & 1)
    return value


@cache
def read_csv(file):
    with file.open() as f:
        return [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]


def reference(path, model, cases=range(8)):
    edges = read_csv(model / "edges.csv")
    frames = read_csv(model / "frames.csv")
    observed = []
    replies = []
    for case in cases:
        rows = [r for r in edges if r["case"] == case]
        prefix = serial_prefix(case)
        image = [PAD] * 512
        if case == 5:
            image[6] = 0x8125
        if case >= 6:
            image[:3] = [0x5080, 0xB000, 1]
            image[256:274] = [0xA021] * 16 + [0xC000, 1]
        stim = prefix + [stimulus(r["ui_in"]) for r in rows]
        result = list(run(path, setup(Chip(), 5 if case >= 6 else 0), image, stim))
        if case >= 6:
            assert sum(x["offered"] for x in result[: len(prefix)]) == 4
        with gzip.open(path / f"case{case}.trace.gz", "wb") as out:
            out.write((path / "trace.txt").read_bytes())
        trace = result[len(prefix) :]
        idle_prefix = bool(prefix)
        commits = []
        for n, (exp, x) in enumerate(zip(rows, trace, strict=True), 1):
            x.update(
                case=case,
                edge=n,
                ui_in=stim[n + len(prefix) - 1] & 255,
                request=request(x),
                miso=x["uo"] & 1,
                ready=x["uo"] >> 1 & 1,
            )
            # The appendix initializes queues/reply directly. Physical setup
            # instead leaves an idle length of 32 until the first CS fall.
            # Check this value explicitly before mapping to the model epoch.
            if x["active"]:
                idle_prefix = False
            if idle_prefix:
                check(path, f"prefix{case}", n, {"count": 32}, x)
                x["count"] = 0
            check(path, f"case{case}", n, exp, x)
            word = exp["request"]
            transfer = word >> 28 == 13
            bad = transfer and exp["reply"] >> 28 == 3
            accepted = transfer and not bad
            extra = {
                "flags": 0 if word == -2 else 10 if word == -1 else 12 + int(bad),
                "offered": 1 << (word >> 20 & 3)
                if accepted and exp["reply"] & 0x800000
                else 0,
                "polled": 1 << (word >> 18 & 3)
                if accepted and exp["reply"] & 0x400000
                else 0,
                "pulled": int(case >= 6 and n == 502),
                "pushed": 4 * int(case >= 6 and n == 34),
            }
            if accepted:
                extra.update(
                    credit=exp["reply"] >> 19 & 7, rx_data=exp["reply"] & 65535
                )
            check(path, f"events{case}", n, extra, x)
            observed.append({k: x[k] for k in exp})
            if x["flags"] & 8:
                commits.append(n)
        if case >= 6:
            assert trace[33]["pushed"] == 4 and trace[499]["commit"] == 1
            check(
                path,
                f"case{case}",
                502,
                {
                    "credit": 1,
                    "offered": 0,
                    "polled": 4,
                    "pulled": 1,
                    "pop": 0x1111,
                    "rx_data": 0x2201,
                    "tx_counts": 3,
                    "rx_counts": 0,
                    "osr": 0x1111,
                    "reply": 0x04482201,
                },
                trace[501],
            )
            (path / f"case{case}.json").write_text(
                json.dumps([trace[i - 1] for i in (34, 500, 501, 502, 503)], indent=2)
            )
        frows = [r for r in frames if r["case"] == case]
        assert len(commits) == len(frows)
        for i, f in enumerate(frows):
            value = shifted(trace, f["start_q"], f["half_q"], f["bits"])
            row = dict(
                f,
                index=i,
                commit_edge=commits[i],
                shifted=value,
                pending_reply=trace[commits[i]]["reply"],
            )
            check(path, f"frame{case}", i, f, row)
            replies.append(row)
        print(f"PASS case{case} edges={len(rows)} frames={len(frows)}", flush=True)
    for name, data in (("edges", observed), ("frames", replies)):
        with (path / (name + ".csv")).open("w") as f:
            writer = csv.DictWriter(f, fieldnames=data[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
