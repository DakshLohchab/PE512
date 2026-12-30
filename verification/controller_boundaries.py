"""Serial-only checks of retained memory, IRQ sources and exact XFER timing."""

import json

from pe512.spec import Cmd, frame, xfer
from verification.controller_sweep import load
from verification.controller_trace import REG, ROOT, ROW, Replay, check, offset


def case400(out):
    b = Replay()
    load(b, 0, [0x5080, 0xB000, 1])
    load(b, 2, [0xA021] * 16 + [0xC000, 1])
    for word in (0x1111, 0x2222, 0x3333, 0x4444):
        b.raw(frame(Cmd.TX, 0, 0, word))
    b.raw(frame(Cmd.RUN, 0, 0, 5))
    e0 = b.commits[-1]

    class Inputs:
        def inputs(self, q, pins):
            e = q // 2 - e0
            bit = 0x2201 >> (15 - e // 2) & 1 if e <= 30 else 0
            return (int(e >= 498) << 3 | bit << 4, 0)

        def after(self, q, pins):
            pass

    b.world = Inputs()
    b.raw(0xD4C8BEEF, start=2 * e0 + 22)
    assert b.commits[-1] == e0 + 502
    assert b.raw(0, start=2 * e0 + 1102) == 0x04482201
    b.raw(xfer(5, 0, 2, 0xBEEF, False))
    assert b.raw(0) == 0x05800000
    rows, trace = check(b, "case400", out, True)
    checkpoints = {}
    for dt in (0, 1, 2, 34, 500, 501, 502, 503):
        a, c, w, p, counts, reply, _, _ = ROW.unpack_from(trace, offset(e0 + dt))
        checkpoints[dt] = {
            "slot": a & 15,
            "commit": a >> 4 & 15,
            "offer_grant": a >> 8 & 15,
            "poll_grant": a >> 12 & 15,
            "pull_grant": a >> 16 & 15,
            "push_grant": a >> 20 & 15,
            "mem_en": c >> 8 & 3,
            "rx_data": c >> 16,
            "word": w,
            "tx0": counts & 7,
            "rx2": counts >> 18 & 7,
            "reply": reply,
            "uo": p & 255,
        }
    assert checkpoints[0]["commit"] == 0 and checkpoints[0]["mem_en"] == 0
    assert checkpoints[1]["mem_en"] == 3 and checkpoints[1]["slot"] == 0
    assert checkpoints[2]["slot"] == 5 and checkpoints[34]["push_grant"] == 4
    assert checkpoints[500]["commit"] == 1
    x = checkpoints[502]
    assert (
        x["word"],
        x["offer_grant"],
        x["poll_grant"],
        x["pull_grant"],
        x["rx_data"],
        x["tx0"],
        x["rx2"],
    ) == (0xD4C8BEEF, 0, 4, 1, 0x2201, 3, 0)
    assert rows[-3][7] == 0x04482201 and rows[-1][7] == 0x05800000
    return {"e0": e0, "relative": checkpoints, "retry": rows[-1][7]}


def irq_table(out):
    b = Replay()
    # One terminal lane, one that enqueues then waits on an empty TX,
    # and one waiting on TX only. Each RUN removes the previous DONE.
    for i, code in enumerate(([1], [0xC000, 0xB000], [0xB000])):
        load(b, i, code)
    checkpoints = []
    for bits in range(8):
        b.raw(frame(Cmd.HALT, 0))
        b.raw(frame(Cmd.FLUSH, 1, 0, 15))
        b.raw(frame(Cmd.CLEAR, 2, 0, 0x7FFF))
        if bits & 4:
            b.raw(frame(15, 3))
        b.raw(frame(Cmd.RUN, 4, 0, 4 | (bits & 3)))
        b.raw(0)
        checkpoints.append(b.chip.cycle)
    _, trace = check(b, "irq", out, True)
    evidence = []
    for expected, e in enumerate(checkpoints):
        pos = offset(e)
        regs = REG.unpack_from(trace, pos + ROW.size)
        sources = (
            int(bool(regs[11] & 4))
            | int(bool(regs[20] & 0x70)) << 1
            | int(bool(regs[1])) << 2
        )
        irq = trace[pos + 12] >> 2 & 1
        assert sources == expected and irq == bool(expected)
        evidence.append({"edge": e, "sources": sources, "irq": irq})
    return evidence


def retained(out):
    b = Replay()
    expected = []
    for lane in range(4):
        values = [0x4000 + (lane << 8) + j for j in range(128)]
        load(b, lane, values)
        op = Cmd.WA if lane < 2 else Cmd.WB
        base = (lane % 2) * 128
        values[0] = 0x8000 + lane
        b.raw(frame(op, 0, base, values[0]))
        b.raw(frame(op, 1, base + 127, 0xBAD))
        assert b.chip.reply >> 28 == 3
        expected.extend(values)
    for kind in (1, 2):
        b.reset_chip(kind)
        for i, w in enumerate(expected):
            b.raw(frame(Cmd.RA if i < 256 else Cmd.RB, i % 16, i % 256))
            assert b.chip.reply == frame(0, i % 16, i % 256, w)
        b.raw(frame(Cmd.RUN, 0, 0, 15))
        assert b.raw(0) == 0x60000000
    rows, trace = check(b, "retained", out, True)
    assert ROW.unpack_from(trace, offset(rows[-1][9]))[6] == 0x80808080
    assert all(rows[-1][13 + 13 + 8 * i] == 0 for i in range(4))
    return {"rewrites": 4, "denied_gaps": 4, "retained_reads": 1024}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    out = ROOT / "run"
    out.mkdir(parents=True, exist_ok=True)
    results = {"case400": case400(out), "irq": irq_table(out), "memory": retained(out)}
    (out / "boundaries.json").write_text(json.dumps(results, indent=2) + "\n")
