"""Reactive external targets. The host has access only to the serial bus."""

import gzip

from sim import ROOT, Pins, digest, live_bus, save, window

from pe512.asm import firmware
from pe512.devices import I2CTarget, SPITarget, UARTSource, World
from pe512.host import Scheduler, StreamError
from pe512.scenario import CFG, vectors
from pe512.spec import Cmd, Status


def world_at(ms, seed, q, variant):
    _, rx = vectors(ms, seed)
    return World(
        UARTSource(rx[1], q + 1517),
        SPITarget(rx[2]),
        I2CTarget(
            rx[3],
            stretch=161 if variant == "stretch" else 0,
            nack=1 if variant == "nack" else -1,
            stuck=variant == "timeout",
        ),
        rise=5,
    )


def stream(b, ms, variant, gap):
    tx, rx = vectors(ms)
    w = b.world = world_at(ms, 512, b.q, variant)
    b.issue(Cmd.RUN, d=15)
    h = Scheduler(tx, b.pending)
    h.run(b, ms, gap)
    assert h.rx[2] == rx[2][: len(h.rx[2])] and h.rx[1] == [
        x << 8 for x in rx[1][: len(h.rx[1])]
    ]
    assert w.spi.tx == tx[2][: len(w.spi.tx)] and len(w.spi.tx) >= 62 * ms
    assert w.uart.words == tx[0][: len(w.uart.words)] and len(w.uart.words) >= 11 * ms
    assert not h.sent and max(h.gaps) <= 570
    if variant == "normal":
        assert len(h.rx[3]) >= 2 * ms and h.rx[3] == rx[3][: len(h.rx[3])]
        w.i2c.verify()
    b.world = None
    return {
        "edges": h.halt - h.e0,
        "reports": h.frames,
        "rx": list(map(len, h.rx)),
        "spi": len(w.spi.tx),
    }


def load(b, ms):
    tx, _ = vectors(ms)
    b.boot(
        [firmware(n) for n in ("uart_tx", "uart_rx", "spi", "i2c")],
        CFG,
        {i: tx[i][:4] for i in (0, 2, 3)},
    )
    assert b.words_written == b.words_compared == 512
    assert b.chip.known == 0x80808080


def restart(b, ms):
    b.issue(Cmd.CLEAR, d=0x7FFF)
    b.issue(Cmd.FLUSH, d=15)
    for a, d in CFG.items():
        b.issue(Cmd.WCFG, a, d)
        b.issue(Cmd.RCFG, a, value=d)
    tx, _ = vectors(ms)
    for i in (0, 2, 3):
        for v in tx[i][:4]:
            b.issue(Cmd.TX, i, v)
    b.flush()
    s = stream(b, ms, "normal", 540)
    assert b.read(Cmd.RCFG, 1) == 0
    return s


def power():
    cases = []
    for seed in (53, 191):
        b = live_bus(seed, True)
        c = b.chip
        try:
            # Three more reset edges after the mandatory first one.
            for _ in range(3):
                assert c.step(rst_n=False) == Pins(2, 0, 0)
            b.q = 2 * c.cycle
            b.advance(b.q + 16)
            assert c.known == 0 and not c.runs
            for op in (Cmd.RA, Cmd.RB):
                for addr in (0, 127, 128, 255):
                    b.issue(op, addr, status=Status.INTERNAL)
            b.flush()
            assert b.read(Cmd.RCFG, 1) == 0x4000
            b.issue(Cmd.CLEAR, d=0x4000)
            b.issue(Cmd.WA, 0, 0xA55A)
            b.issue(Cmd.RUN, d=15, status=Status.PARTIAL)
            b.issue(Cmd.RCFG, 1, value=32)
            b.flush()
            assert c.known == 1 and not c.runs
            load(b, 1)
            traffic = stream(b, 1, "normal", 540)
            assert c.runs == 1 and not c.enabled and b.read(Cmd.RCFG, 1) == 0
            cases.append(
                {
                    "seed": seed,
                    "initial_known": hex(c.initial >> 16),
                    "initial_word": hex(c.initial & 65535),
                    "masked": 8,
                    "traffic": traffic,
                }
            )
        finally:
            c.close()
    assert (
        len({v["initial_word"] for v in cases})
        == len({v["initial_known"] for v in cases})
        == 2
    )
    print("PASS fresh randomized lifetimes", cases, flush=True)
    save("power", cases)


def live():
    results = {}
    for variant in ("normal", "timeout", "nack"):
        label = "512-" + variant
        expected = gzip.decompress((ROOT / (label + ".pins.gz")).read_bytes())
        b = live_bus()
        try:
            load(b, 10)
            report = stream(b, 10, variant, "vary")
            actual = b.chip.capture
            if actual != expected:
                e = next(
                    (
                        i // 5 + 1
                        for i, (x, y) in enumerate(zip(actual, expected))
                        if x != y
                    ),
                    len(actual) // 5,
                )
                save(
                    "live-first",
                    dict(
                        edge=e,
                        **window("recorded", expected, 5, e),
                        **window("live", actual, 5, e),
                    ),
                )
                raise AssertionError((variant, e))
            report.update(pin_sha=digest(actual), compared_edges=len(actual) // 5)
            assert (
                b.read(Cmd.RCFG, 1)
                == {"normal": 0, "timeout": 0x2200, "nack": 0x200}[variant]
            )
            if variant != "normal":
                report["recovery"] = restart(b, 1)
            print("PASS live", variant, report, flush=True)
            results[variant] = report
        finally:
            b.chip.close()
    save("live", results)


def spacing():
    for d in (23, 24):
        s = Scheduler(vectors(1)[0])
        s.build(0, True)
        for i in range(1, d):
            s.build(i)
            s.receive(i - 2, 0 if i <= 2 else (i - 2) % 16 << 24)
        try:
            s.build(d, True)
        except StreamError as ex:
            assert d == 23 and str(ex) == "substitution spacing" and s.stopped
        else:
            assert d == 24 and s.sent[d] is None
    print("PASS NOP spacing 23 rejected, 24 accepted")


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "power":
        spacing()
        power()
    else:
        live()
