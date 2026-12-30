"""Raw serial opcode/address matrix and timed collision controls."""

import json
from collections import Counter

from pe512.spec import base, frame, xfer
from verification.controller_trace import ROOT, Replay, check


def load(b, lane, code):
    for i in range(128):
        b.raw(
            frame(
                1 if lane < 2 else 11,
                i % 16,
                128 * (lane % 2) + i,
                code[i] if i < len(code) else 1,
            )
        )
        assert not b.chip.reply >> 28


def matrix(out, running):
    b = Replay()
    if running:
        for lane in range(4):
            load(b, lane, [1])
        b.raw(frame(7, 0, 0, 15))
    statuses = Counter()
    for op in range(16):
        for a in range(256):
            for d in (0, 65535):
                assert b.chip.running == running
                b.raw(frame(op, a % 16, a, d))
                statuses[b.chip.reply >> 28] += 1
                if running and not b.chip.running:
                    assert op == 8 and a == d == 0
                    b.raw(frame(7, 0, 0, 15))
    assert sum(statuses.values()) == 8192
    b.raw(0)
    check(b, f"matrix-{int(running)}", out)
    return statuses


def masks(out):
    b = Replay()
    for lane in range(4):
        load(b, lane, [1])
    for a in range(4, 7):
        for j in range(3 if a == 6 else 5):
            for v in range(8):
                b.raw(frame(3, 0, a, v << (3 * j)))
                assert b.chip.reply >> 28 == 3 * (v > 4)
    for i in range(4):
        for pin in range(32):
            b.raw(frame(3, 0, base(i) + 1, pin))
            assert bool(b.chip.reply >> 28) == (pin not in (*range(5), *range(10, 18)))
    for m in range(16):
        for lane in range(4):
            b.raw(frame(5, 1, lane, m))
        b.raw(frame(9, 4, 0, m))
        b.raw(frame(7, 7, 0, m))
        assert b.chip.running == bool(m)
        b.raw(frame(4, 8, 0, 0))
        assert b.chip.reply & 65535 == 1 + bool(m)
        b.raw(frame(8, 9))
    b.raw(0xD4C8BEEF, bits=31)
    b.raw(0xD4C8BEEF, bits=33)
    b.raw(0xDA400001)
    b.raw(0)
    check(b, "masks", out, True)


def collisions(out):
    results = {}
    for legacy in (False, True):
        for tx in (False, True):
            b = Replay()
            # WAIT on input zero. Drive its synchronized high on E538.
            lane = 0 if tx else 2
            load(b, lane, [0x5080, 0xB000 if tx else 0xC000, 1])
            if tx:
                for w in [0x1111, 0x2222, 0x3333, 0x4444]:
                    b.raw(frame(5, 0, 0, w))
            b.raw(frame(7, 0, 0, 1 << lane))
            e0 = b.commits[-1]

            class Pulse:
                def inputs(self, q, pins, start=e0):
                    return (8 * int(q // 2 >= start + 536), 0)

                def after(self, q, pins):
                    pass

            b.world = Pulse()
            if legacy:
                w = frame(5, 4, 0, 0xBEEF) if tx else frame(6, 4, 2)
            else:
                w = xfer(4, 0, 2, 0xBEEF if tx else None, not tx)
            b.raw(w, start=b.last_start + 1080)
            assert b.commits[-1] == e0 + 540
            reply = b.raw(0)
            assert reply >> 28 == ((4 if tx else 5) if legacy else 0)
            name = f"tie-{int(tx)}-{int(legacy)}"
            _, trace = check(b, name, out, True)
            from verification.controller_trace import ROW, offset

            actions, _, _, _, counts, _, _, _ = ROW.unpack_from(trace, offset(e0 + 540))
            assert (actions >> 8) & 255 == 0
            if tx:
                assert actions & 65536 and counts == 3
            else:
                assert actions & (4 << 20) and counts == 1 << 18
            results[name] = {
                "edge": e0 + 540,
                "actions": actions,
                "counts": counts,
                "reply": reply,
            }
    return results


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    out = ROOT / "run"
    masks(out)
    report = {"ties": collisions(out)}
    for state in (False, True):
        report[str(state)] = matrix(out, state)
    (out / "sweep.json").write_text(json.dumps(report, indent=2) + "\n")
