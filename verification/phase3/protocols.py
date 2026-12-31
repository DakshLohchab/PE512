"""Single-lane serial tests against real controller pins, including invalid traffic."""

import csv
from pathlib import Path

import wires
from live import CFG, Cmd, I2CTarget, SPITarget, UARTSource, World, firmware
from sim import OUT, live_bus, save


def prepare(b, lane, name, config=CFG):
    b.half = 60
    for read in (False, True):
        for i, v in enumerate(firmware(name).image):
            addr = (lane % 2) * 128 + i
            if read:
                b.issue(Cmd.RA if lane < 2 else Cmd.RB, addr, value=v)
            else:
                b.issue(Cmd.WA if lane < 2 else Cmd.WB, addr, v)
    for a, v in config.items():
        b.issue(Cmd.WCFG, a, v)
        b.issue(Cmd.RCFG, a, value=v)
    b.flush()
    b.half = 15


def run(b, lane, target, words=()):
    b.issue(Cmd.FLUSH, d=15)
    b.issue(Cmd.CLEAR, d=0x7FFF)
    for v in words:
        b.issue(Cmd.TX, lane, v)
    b.flush()
    b.world = target(b.q)
    b.issue(Cmd.RUN, d=1 << lane)
    return b.commits[-1] * 2


def finish(b):
    b.issue(Cmd.HALT)
    b.flush()
    b.world = None
    assert not b.chip.enabled


def serial(b):
    prepare(b, 1, "uart_rx")
    reports = []
    for k in (0, 1, 2, 17, 32, 33, 64, 65, "idle", "pulse", "stop"):
        payload = (
            [0, 255, 85, 170] if isinstance(k, int) else [165 if k == "pulse" else 85]
        )

        def make(q, k=k, payload=payload):
            source = UARTSource(
                payload,
                q + 1200 + k if isinstance(k, int) else q + 1301,
                bad=[0] if k == "stop" else [],
            )
            w = World(source)
            if k == "pulse":
                w.source = UARTSource(payload, q + 16000)
                original = w.inputs

                def pulse(t, pins):
                    ui, pad = original(t, pins)
                    return (ui & ~8 if q + 1200 <= t < q + 1460 else ui), pad

                w.inputs = pulse
            return w

        start = run(b, 1, make)
        if k == "idle":
            b.world.source = UARTSource(payload, start + 120000)
        b.advance(start + (133000 if k == "idle" else 43000))
        b.flush()
        err = b.read(Cmd.RCFG, 1)
        assert err == (128 if k == "stop" else 0), (k, err)
        result = [b.read(Cmd.RX, 1) for _ in payload] if not err else []
        assert result == ([] if err else [x << 8 for x in payload])
        assert b.read(Cmd.RCFG, 28) == 0
        stream = b.chip.capture[5 * (start // 2 - 1) :: 5].translate(
            bytes(i >> 3 & 1 for i in range(256))
        )
        if k == "stop":
            assert b.world.uart_in.errors
            try:
                wires.uart(stream)
            except AssertionError as exc:
                assert exc.args[0][0] == "UART framing"
            else:
                raise AssertionError("invalid stop accepted by decoder")
        else:
            if k == "pulse":
                i = stream.index(0)
                assert stream.index(1, i) - i == 130
                stream = stream[i + 130 :]
            assert wires.uart(stream) == payload
        reports.append(
            {
                "offset": k,
                "start": start,
                "first_q": b.world.source.edges[0][0],
                "error": err,
                "words": result,
            }
        )
        finish(b)
    save("uart", reports)
    print("PASS UART", len(reports))


def finite(b):
    modes = []
    for m in range(4):
        idle = m >> 1
        prepare(b, 2, "spi" + str(m), {**CFG, 3: 9 | idle << 1})
        run(b, 2, lambda _, m=m: World(spi=SPITarget([0xB38A], m)), [0x4231])
        b.advance(b.q + 2300)
        b.flush()
        assert (
            b.read(Cmd.RX, 2) == 0xB38A
            and b.read(Cmd.RCFG, 1) == b.read(Cmd.RCFG, 36) == 0
        )
        s = b.world.spi
        assert [v for q, v in s.selected] == [0, 1] and len(s.edges) == 32
        on, off = [q for q, v in s.selected]

        def pins(t):
            j = 5 * (t // 2 - 1)
            return b.chip.capture[j + 2], b.chip.capture[j]

        assert all((pins(t)[0] >> 4) & 5 == 4 | idle for t in (on - 2, off, off + 2))
        tx = rx = 0
        for j, (q, v) in enumerate(s.edges):
            out, ui = pins(q)
            assert (
                on < q < off
                and not out & 64
                and out >> 4 & 1 == v == idle ^ (1 - j % 2)
            )
            assert j == 0 or q - s.edges[j - 1][0] == 60
            if j % 2 == m % 2:
                launch = s.edges[j - 1][0] if j else on
                assert q - launch > 0
                # The target launches at the edge. The OUT instruction follows
                # after five lane slots for CPHA0 or one slot for CPHA1.
                change = launch + (4 if m & 1 else 20)
                assert q - change == (56 if m & 1 else 40)
                assert all((pins(t)[1] ^ ui) & 16 == 0 for t in range(launch + 2, q, 2))
                assert all((pins(t)[0] ^ out) & 32 == 0 for t in range(change, q, 2))
                assert all(
                    (pins(t)[0] ^ pins(launch)[0]) & 32 == 0
                    for t in range(launch, change, 2)
                )
                tx = tx * 2 + (out >> 5 & 1)
                rx = rx * 2 + (ui >> 4 & 1)
        assert (tx, rx) == (0x4231, 0xB38A)
        modes.append(
            {
                "mode": m,
                "setup_q": s.edges[0][0] - on,
                "release_q": off - s.edges[-1][0],
                "tx": tx,
                "rx": rx,
            }
        )
        finish(b)
    save("finite", modes)
    print("PASS SPI", modes)


def sweep(b):
    prepare(b, 3, "i2c")
    rows = []
    special = {}
    for rise, stretch, k in [(5, 0, 9)] + [
        (r, 161, p) for r in (0, 5, 34, 60, 120) for p in range(1, 10)
    ]:
        t = I2CTarget([170, 187], stretch=stretch, stretch_on=k)
        run(
            b,
            3,
            lambda _, t=t, rise=rise: World(i2c=t, rise=rise),
            [0xA000, 0x5A00, 0x3300, 0xA100],
        )
        b.advance(b.q + 90000)
        events = b.world.bus.log
        tokens, mins, sr, _ = wires.i2c(events)
        assert tokens[:9] == [
            "S",
            (160, 0),
            (90, 0),
            (51, 0),
            "Sr",
            (161, 0),
            (170, 0),
            (187, 1),
            "P",
        ]
        assert len(sr) == 1 and bool(t.stretches) == bool(stretch)
        rows.append(
            [
                rise,
                stretch,
                k,
                len(t.stretches),
                *[
                    mins[x]
                    for x in ("sr_setup", "period", "low", "high", "setup", "free")
                ],
                1,
            ]
        )
        if not stretch:
            special["threshold"] = wires.threshold(events)
            special["real"] = sr
        b.flush()
        assert b.read(Cmd.RCFG, 1) == 0 and [b.read(Cmd.RX, 3) for _ in range(2)] == [
            170,
            187,
        ]
        finish(b)
    with Path("docs/results/sweep.csv").open() as f:
        ref = list(csv.reader(f))
    with (OUT / "sweep.csv").open("w") as f:
        csv.writer(f, lineterminator="\n").writerows([ref[0], *rows])
    for i, row in enumerate(rows):
        assert row == list(map(int, ref[i + 1])), (i, row, ref[i + 1])
    assert len(rows) == len(ref) - 1 == 46
    for name, target, code, expected in [
        ("address", I2CTarget(address=81), 512, ["S", (160, 1), "P"]),
        ("data", I2CTarget(nack=1), 512, ["S", (160, 0), (90, 1), "P"]),
        ("stuck", I2CTarget(stuck=True), 0x2200, ["S"]),
    ]:
        run(
            b,
            3,
            lambda _, target=target: World(i2c=target, rise=11),
            [0xA000, 0x5A00, 0x3300, 0xA100],
        )
        b.advance(b.q + 50000)
        b.flush()
        assert b.read(Cmd.RCFG, 1) == code and not b.pins.uio_oe and b.pins.uo_out & 4
        tokens, mins, _, _ = wires.i2c(b.world.bus.log)
        assert tokens == expected, (name, tokens)
        special[name] = {
            "error": code,
            "events": tokens,
            "minima": mins,
            "oe": b.pins.uio_oe,
        }
        finish(b)
    save("i2c", special)
    print("PASS I2C", len(rows), special)


if __name__ == "__main__":
    import sys

    for func in (serial, finite, sweep):
        if len(sys.argv) > 1 and func.__name__ not in sys.argv:
            continue
        b = live_bus()
        try:
            func(b)
        finally:
            b.chip.close()
