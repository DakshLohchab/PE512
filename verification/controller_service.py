"""Full serial boot, fresh pin-level device replay, and scheduler playback."""

import json
from copy import deepcopy
from unittest.mock import patch

from pe512.asm import firmware
from pe512.chip import Pins
from pe512.devices import I2CTarget, SPITarget, UARTSource, World
from pe512.host import Scheduler, TimingError
from pe512.scenario import CFG, experiment, vectors
from pe512.spec import frame
from verification.controller_trace import ROOT, ROW, Replay, check, offset
from verification.spi_traffic import SerialPlayback


class Margin:
    def __init__(self, seed):
        self.gaps = iter([540] * 4 + [543])

    def randint(self, low, high):
        assert (low, high) == (540, 570)
        return next(self.gaps, 570)


def workload(b, tx, name, gap, nops, out):
    start = b.q
    begin = len(b.log)
    assert b.half == 15
    try:
        s, world, expected = experiment(b, ms=1, gap=gap, nops=nops)
    except TimingError as ex:
        assert str(ex) == "commit gap 571" and gap == 571
    rows, trace = check(b, name, out)
    # Derive the playback transcript from observed MISO. Commit edges have
    # already been checked against every raw end strobe in the trace.
    frames = []
    for row in rows[begin:]:
        assert row[3] == 15
        frames.append(
            {
                "start": row[4],
                "rise": row[4] + 977,
                "word": row[5],
                "edge": row[6],
                "shifted": row[7],
                "half": 15,
                "bits": 32,
            }
        )
    host = Scheduler(tx, frame(0, b.tag))
    playback = SerialPlayback(frames)
    try:
        host.run(playback, 1, gap, nops=nops)
    except TimingError as ex:
        assert host.stopped and gap == 571 and str(ex) == "commit gap 571"
        return {"abort": True, "frames": frames}
    assert not host.sent and host.rx == expected.rx and host.next == expected.next
    assert host.gaps == expected.gaps and not list(playback.frames)
    assert frames[0]["word"] == frame(7, b.tag, 0, 15) and frames[-1]["word"] == 0
    _, rx = vectors(1)
    fresh = World(
        UARTSource(rx[1], start + 1517), SPITarget(rx[2]), I2CTarget(rx[3]), rise=5
    )
    fresh.bus.cutoff = host.halt * 2
    n = begin
    prev = Pins(2, 0, 0)
    pulls = [[] for _ in range(4)]
    pushes = [[] for _ in range(4)]
    extrema = [[4, 0, 4, 0] for _ in range(4)]
    margin = []
    for e in range(start // 2 + 1, b.chip.cycle + 1):
        a, _, _, p, counts, _, _, _ = ROW.unpack_from(trace, offset(e))
        raw = b.chip.stim[e - 1]
        ui, pad = fresh.inputs(2 * e, prev)
        assert raw & 0xFFF8 == ui | (pad << 8), (name, e)
        prev = Pins(p & 255, p >> 8 & 255, p >> 16 & 255)
        fresh.after(2 * e, prev)
        if raw & (1 << 19):
            n += 1
        if not host.e0 <= e < host.halt:
            continue
        assert a >> 24 == (a >> 16) & 255, (name, e, "FIFO block")
        for i in range(4):
            if a >> (16 + i) & 1:
                pulls[i].append(e - host.e0)
            if a >> (20 + i) & 1:
                pushes[i].append(e - host.e0)
            t, r = (counts >> (3 * i)) & 7, (counts >> (12 + 3 * i)) & 7
            lo, hi, lr, hr = extrema[i]
            extrema[i] = [min(t, lo), max(t, hi), min(r, lr), max(r, hr)]
        dt = e - host.e0
        if 7684 <= dt <= 8644 and (a >> 16 & 4 or a >> 8 & 4):
            margin.append((dt, a >> 16 & 4, a >> 8 & 4, counts >> 6 & 7))
    assert n == len(rows) and extrema == s["fifo_tx_min_max_rx_min_max"]
    assert (
        fresh.uart.words == world.uart.words
        and fresh.uart_in.words == world.uart_in.words
    )
    assert fresh.spi.tx == world.spi.tx and fresh.spi.rx == world.spi.rx
    fresh.i2c.verify()
    assert fresh.i2c.events == world.i2c.events
    assert pulls[2] == list(range(4, s["cycles"], 960))
    assert pushes[2] == list(range(962, s["cycles"], 960))
    if name == "margin":
        assert host.gaps == [540] * 4 + [543] + [570] * (host.frames - 5)
        assert margin == [(7684, 4, 0, 0), (8403, 0, 4, 1), (8644, 4, 0, 0)], margin
    s.pop("seconds")
    s.update(
        pulls=pulls,
        pushes=pushes,
        slots=frames,
        margin=margin,
        nops=list(nops),
        blocks=0,
        rx=host.rx,
    )
    print(
        "PASS external replay",
        name,
        s["cycles"],
        s["frames"],
        s["max_gap"],
        extrema,
        margin,
    )
    return s


def main():
    tx, _ = vectors(1)
    b = Replay()
    prefill = {i: tx[i][:4] for i in (0, 2, 3)}
    b.boot([firmware(k) for k in ("uart_tx", "uart_rx", "spi", "i2c")], CFG, prefill)
    assert b.words_written == b.words_compared == 512
    for i, words in prefill.items():
        assert list(b.chip.lanes[i].tx) == words
    out = ROOT / "run"
    results = {"prefill": prefill}
    for name, gap, nops in [
        ("540", 540, ()),
        ("570", 570, ()),
        ("vary", "vary", ()),
        ("nop", 570, range(0, 100, 24)),
        ("571", 571, ()),
        ("margin", "vary", (12,)),
    ]:
        if name == "margin":
            with patch("pe512.host.Random", Margin):
                results[name] = workload(deepcopy(b), tx, name, gap, nops, out)
        else:
            results[name] = workload(deepcopy(b), tx, name, gap, nops, out)
        (out / "service.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
