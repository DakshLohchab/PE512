"""Recheck directed collisions, alias rejection and priority from native traces."""

import gzip
import struct
from array import array
from types import SimpleNamespace

from sim import OUT, PROBE, ct, observed, save

from pe512.spec import Cmd, frame
from verification.controller_boundaries import case400, irq_table
from verification.controller_sweep import collisions, load, masks


def row(trace, e):
    return struct.unpack_from("<8I40H", trace, ct.offset(e))


def wave(name, fields, items):
    with (OUT / (name + ".vcd")).open("w") as f:
        print("$timescale 1ps $end\n$scope module edges $end", file=f)
        for i, (field, n) in enumerate(fields):
            print(f"$var wire {n} s{i} {field} $end", file=f)
        print("$upscope $end\n$enddefinitions $end", file=f)
        old = [None] * len(fields)
        for t, values in enumerate(items):
            print("#" + str(round(t * 1e6 / 60)), file=f)
            for i, (value, (_, n)) in enumerate(zip(values, fields, strict=True)):
                if old[i] != value:
                    assert 0 <= value < 2**n
                    print(f"b{value:0{n}b} s{i}", file=f)
                    old[i] = value


def drain():
    import json

    from sim import ROOT

    s = json.loads((OUT / "long.json").read_text())
    p = gzip.decompress((ROOT / "long.pins.gz").read_bytes())
    wave(
        "drain",
        [
            ("absolute_edge", 24),
            ("SCLK", 1),
            ("MOSI", 1),
            ("CSn", 1),
            ("MISO", 1),
            ("READY", 1),
            ("IRQ", 1),
        ],
        (
            (e, *(p[(e - 1) * 5 + j] >> i & 1 for j in (0, 2) for i in range(3)))
            for e in range(s["cutoff"] - 32, len(p) // 5 + 1)
        ),
    )


def race():
    case = case400(OUT)
    e0 = case["e0"]
    trace = bytearray(gzip.decompress((OUT / "case400.trace.gz").read_bytes()))
    stim = array("I", gzip.decompress((OUT / "case400.raw.gz").read_bytes()))
    chip = SimpleNamespace(stim=stim, trace=trace, cycle=len(stim))
    _pins, probes = observed(SimpleNamespace(chip=chip), "case400", e0)
    data = []
    for dt in range(470, 536):
        a, c, w, p, count, r, *_ = row(trace, e0 + dt)
        osr = PROBE.unpack_from(probes, 36 * dt)[5] & 65535
        data.append(
            (
                dt,
                w,
                r,
                a >> 8 & 15,
                a >> 12 & 15,
                a >> 16 & 15,
                count & 7,
                count >> 18 & 7,
                osr,
                c >> 16,
                p & 1,
            )
        )
        if dt == 502:
            assert osr == 0x1111 and r == 0x04482201
            case["osr0"] = osr
    wave(
        "E502",
        [
            ("relative_edge", 10),
            ("word", 32),
            ("reply", 32),
            ("offer", 4),
            ("poll", 4),
            ("pull", 4),
            ("tx0_count", 3),
            ("rx2_count", 3),
            ("osr0", 16),
            ("rx_data", 16),
            ("MISO", 1),
        ],
        data,
    )
    return case


def priority():
    result = {}
    for op, a, d in [(Cmd.CLEAR, 0, 32767), (Cmd.HALT, 0, 0), (Cmd.RCFG, 23, 0)]:
        b = ct.Replay()
        load(b, 0, [0x5080, 1])
        b.raw(frame(Cmd.WCFG, 1, 18, 270))
        b.raw(frame(Cmd.RUN, 2, 0, 1))
        start = b.commits[-1]
        b.raw(frame(op, 3, a, d), start=b.last_start + 1080)
        assert b.commits[-1] == start + 540
        reply = b.raw(0)
        assert reply == frame(0, 3, a, 269 if a else 0)
        _, trace = ct.check(b, "age-" + op.name, OUT)
        before, after = [row(trace, start + t) for t in (539, 540)]
        assert before[16] == 256 and before[18] == 270 and before[23] == 269
        assert after[23] == 0 and after[9] == (0 if op == Cmd.HALT else 0x440)
        assert bool(after[7] & 4096) == (op != Cmd.HALT)
        result[op.name] = {
            "E0": start,
            "age": [before[23], after[23]],
            "error": after[9],
            "reply": hex(reply),
        }
    return result


def invalid():
    b = ct.Replay()
    b.raw(frame(1, 15, 0, 0xDEAD))
    b.raw(frame(5, 0, 0, 0x1122))
    observations = []
    for bits, w in [
        (31, 0xD4C8BEEF),
        (33, 0xD4C8BEEF),
        (32, 0x35020123 | 0x400000),
        (32, 0x56041111),
        (32, 0x67040000),
        (32, 0x1802FFFF),
        (32, 0x4AFF0000),
        (32, 0xDA400001),
        (32, 0x9B010001),
    ]:
        b.raw(w, bits=bits)
        e = b.commits[-1]
        response = b.raw(0)
        assert response >> 28 == (1 if bits != 32 else 3)
        observations.append((e, bits, hex(w), hex(response)))
    b.raw(frame(2, 1, 0))
    assert b.raw(0) == 0x0100DEAD
    _, trace = ct.check(b, "rejected", OUT)
    for e, *_ in observations:
        x, y = row(trace, e - 1), row(trace, e)
        assert not y[0] and not (y[1] & 0xFFFC)
        assert x[4] == y[4] and x[6] == y[6] and x[8] == y[8] and x[10:] == y[10:]
    b = ct.Replay()
    load(b, 0, [0xF000])
    load(b, 1, [0xB000])
    b.raw(frame(5, 0, 1, 0xBEEF))
    b.raw(frame(7, 1, 0, 1))
    start = b.commits[-1]
    b.raw(0)
    _, trace = ct.check(b, "fault-disabled", OUT)
    for e in range(start, start + 501):
        x = row(trace, e)
        assert x[4] == 8 and not x[0] & 0xFFFFFFF0 and x[30] == 0 and not x[27] & 2
        if e >= start + 2:
            assert x[9] == 64 and x[19] & 8 and x[3] & 4
    return {"denied": observations, "disabled_tx1": 1, "pad_error": x[9]}


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        drain()
    else:
        save(
            "races",
            {
                "priority": priority(),
                "invalid": invalid(),
                "case400": race(),
                "irq": irq_table(OUT),
                "ties": collisions(OUT),
            },
        )
        masks(OUT)
