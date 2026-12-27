"""Pin-level boot, streaming traffic, independent scoreboards and accounting."""

from random import Random
from time import perf_counter

from .asm import firmware
from .chip import Chip
from .devices import I2CTarget, SPITarget, UARTSource, World
from .host import Bus, Scheduler
from .spec import HZ, QHZ, Cmd, base

SEED = 512
LIMITS = [5100, 5100, 960, 5340]
CFG = {
    2: 3,
    3: 9,
    4: 1 | 3 << 3 | 3 << 6 | 3 << 9,
    5: 4 | 4 << 3,
    base(0): 0x1047,
    base(1): 0x1047,
    base(1) + 1: 0,
    base(1) + 2: 0,  # Normal UART listening permits an arbitrarily long idle.
    base(2): 256,
    base(3): 10 << 8,
    base(3) + 1: 10,
    base(3) + 2: 64,
}


def vectors(ms, seed=SEED):
    rng = Random(seed)

    def data(n, b=8):
        return [rng.getrandbits(b) for _ in range(n)]

    uart = [0, 255, 85, 170] + data(ms * 13 + 16)
    ir = data(ms * 12 + 16)
    iw = [v << 8 for _ in range(ms * 3 + 8) for v in [160, *data(2), 161]]
    tx = [uart, [], data(ms * 66 + 32, 16), iw]
    return tx, [[], [170, 85, 255, 0] + data(ms * 13 + 16), data(ms * 66 + 32, 16), ir]


def boot(ms=10, reverse=False):
    tx, _ = vectors(ms)
    bus = Bus(Chip(reverse=reverse, debug=True))
    bus.boot(
        [firmware(name) for name in ("uart_tx", "uart_rx", "spi", "i2c")],
        CFG,
        {i: tx[i][:4] for i in (0, 2, 3)},
    )
    return bus


class Audit:
    """Passive only. The external host never uses this data."""

    def __init__(self, trace=None):
        self.trace = trace
        self.start = None
        self.stats = {}
        self.extremes = [[4, 0, 4, 0] for _ in range(4)]
        self.errors = []
        self.faults = []
        self.halt = None

    def __call__(self, c, p, b):
        if c.host_commit is not None:
            if c.host_commit >> 28 == 7:
                self.start = c.cycle
            if c.host_commit >> 28 == 8:
                self.halt = c.cycle
        if self.start is None or self.halt is not None:
            return
        if self.trace:
            self.trace(c, p, b)
        if c.error != (self.errors[-1][1] if self.errors else 0):
            self.errors.append((c.cycle - self.start, c.error))
        changed = bool(c.grant) or c.cycle == self.start
        for ev in c.events:
            if ev[0] in ("timeout", "fault"):
                self.faults.append((c.cycle - self.start, *ev))
                assert ev[1] == 3 and p.uio_oe & 3 == 0 and p.uo_out & 4
                continue
            event, i, _pc, w = ev
            op = w >> 12
            if op not in (11, 12):
                continue
            changed = True
            k = f"{i}.{'TX' if op == 11 else 'RX'}.{event}"
            st = self.stats.setdefault(
                k,
                {
                    "count": 0,
                    "min": None,
                    "last": None,
                    "first": c.cycle - self.start,
                    "misses": 0,
                },
            )
            now = c.cycle - self.start
            if st["last"] is not None:
                dt = now - st["last"]
                if st["min"] is None or dt < st["min"]:
                    st["min"] = dt
                if dt < LIMITS[i]:
                    st["misses"] += 1
            st["last"] = now
            st["count"] += 1
        if changed:
            for i, l in enumerate(c.lanes):
                a, b1, r, s = self.extremes[i]
                t, u = len(l.tx), len(l.rx)
                self.extremes[i] = [min(a, t), max(b1, t), min(r, u), max(s, u)]

    def count(self, i, side, event="commit"):
        return self.stats.get(f"{i}.{side}.{event}", {}).get("count", 0)


def compare(key, a, b):
    if a != b:
        j = next(
            (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y),
            min(len(a), len(b)),
        )
        raise AssertionError((key, j, len(a), len(b), a[j : j + 4], b[j : j + 4]))


def experiment(bus, ms=10, gap=540, variant="normal", phase=17, trace=None, nops=()):
    start = perf_counter()
    tx, rx = vectors(ms)
    q = bus.q
    target = I2CTarget(
        rx[3],
        stretch=161 if variant == "stretch" else 0,
        nack=1 if variant == "nack" else -1,
        stuck=variant == "timeout",
    )
    world = World(UARTSource(rx[1], q + 1500 + phase), SPITarget(rx[2]), target, rise=5)
    audit = Audit(trace)
    bus.world = world
    bus.observe = audit
    bus.issue(Cmd.RUN, d=15)
    sched = Scheduler(tx, bus.pending)
    sched.run(bus, ms, gap, SEED, nops)
    return score(bus, sched, world, tx, rx, audit, variant, start, ms, phase)


def score(bus, s, w, tx, rx, a, variant, start, ms, phase):
    c = bus.chip
    cycles = s.halt - s.e0
    assert a.start == s.e0 and a.halt == s.halt and s.last - s.e0 >= ms * 60000
    assert (
        not c.running
        and c.pins.uio_oe == 0
        and c.pins.uo_out >> 3 == 9
        and s.halt * 2 == w.bus.cutoff
    )
    assert len(s.gaps) == s.frames and max(s.gaps) <= 570
    assert s.halt == s.last + 540 and s.halt - s.e0 == sum(s.gaps) + 540
    assert not s.sent and not c.read_pending and c.reply == 0
    assert all(l.load == 128 and not l.enabled for l in c.lanes)
    bad = variant in ("timeout", "nack")
    expected = {"timeout": 0x2200, "nack": 0x200}.get(variant, 0)
    assert c.error == expected and [x[1] for x in a.errors] == (
        [expected] if expected else []
    ), (c.error, a.errors, a.faults)
    assert all(st["misses"] == 0 for st in a.stats.values()), a.stats
    trailing = []
    for i, l in enumerate(c.lanes):
        pops = a.count(i, "TX")
        pushes = a.count(i, "RX")
        assert (
            a.count(i, "TX", "attempt") == pops
            and a.count(i, "RX", "attempt") == pushes
        )
        assert s.next[i] == pops + len(l.tx) and pushes == len(s.rx[i]) + len(l.rx)
        compare("pending TX", list(l.tx), tx[i][pops : s.next[i]])
        expect = [[], [v << 8 for v in rx[1]], rx[2], rx[3]][i]
        compare("returned and pending RX", s.rx[i] + list(l.rx), expect[:pushes])
        trailing.append(
            {
                "accepted": s.next[i],
                "pulled": pops,
                "pushed": pushes,
                "returned": len(s.rx[i]),
                "tx": list(l.tx),
                "rx": list(l.rx),
                "osr": l.osr,
                "isr": l.isr,
                "pc": l.pc,
            }
        )
    uart, spi, ic = w.uart, w.spi, w.i2c
    compare("UART TX", uart.words, tx[0][: len(uart.words)])
    compare("UART RX wire", w.uart_in.words, rx[1][: len(w.uart_in.words)])
    assert not uart.errors and not w.uart_in.errors
    assert len(uart.words) >= 11 * ms and a.count(1, "RX") >= 11 * ms
    assert 0 <= a.count(0, "TX") - len(uart.words) <= 1
    assert abs(a.count(1, "RX") - len(w.uart_in.words)) <= 1
    baud = 10 * QHZ * (len(uart.starts) - 1) / (uart.starts[-1] - uart.starts[0])
    assert abs(baud - 115200) < 100
    periods = [b - a for a, b in zip(uart.starts, uart.starts[1:], strict=False)]
    assert min(periods) >= 10416 and max(periods) <= 10420
    assert uart.starts[0] - 2 * s.e0 > 0 and uart.edges[0][1] == 0
    compare("MOSI", spi.tx, tx[2][: len(spi.tx)])
    compare("MISO", spi.rx, rx[2][: len(spi.rx)])
    assert len(spi.tx) >= 62 * ms and len(spi.selected) == 2
    assert spi.selected[0][1] == 0 and spi.selected[1] == (s.halt * 2, 1)
    assert (
        spi.edges[0][0] - spi.selected[0][0] == 56
        and 0 < s.halt * 2 - spi.edges[-1][0] <= 60
    )
    assert spi.a == (tx[2][len(spi.tx)] >> (16 - spi.partial))
    assert spi.b == (rx[2][len(spi.rx)] >> (16 - spi.partial))
    assert (
        0 <= a.count(2, "TX") - len(spi.tx) <= 1
        and 0 <= len(spi.tx) - a.count(2, "RX") <= 1
    )
    ic.verify()
    expected_events = []
    for j in range(len(rx[3]) // 2):
        row = [v >> 8 for v in tx[3][4 * j : 4 * j + 4]]
        if len(row) < 4:
            break
        expected_events += [
            "S",
            *(f"{v:02X} ACK" for v in row[:3]),
            "Sr",
            "A1 ACK",
            f"{rx[3][j * 2]:02X} ACK",
            f"{rx[3][j * 2 + 1]:02X} NACK",
            "P",
        ]
    if variant == "timeout":
        expected_events = ["S"]
    if variant == "nack":
        expected_events = ["S", "A0 ACK", f"{tx[3][1] >> 8:02X} NACK", "P"]
    actual = [m for q, m in ic.events if q < 2 * s.halt]
    compare(
        "I2C events", actual, expected_events if bad else expected_events[: len(actual)]
    )
    assert len(ic.sr_setup) == actual.count("Sr")
    if bad:
        assert w.bus.oe == 0
        if variant == "timeout":
            assert w.bus.line & 2 == 0 and not actual.count("P")
        assert len(a.faults) == 1 and a.faults[0][2] == 3
        assert a.faults[0][1] == ("timeout" if variant == "timeout" else "fault")
    else:
        assert actual.count("P") >= ms and a.count(3, "RX") >= ms * 2
        assert ic.free and ic.setup and ic.period
        assert ic.sr_setup
        # Address/data octets are pulled before transmission. Controller RX is
        # pushed just before the ACK. Only one byte can straddle the cutoff.
        writes = sum(i % 9 in (1, 2, 3, 5) for i in range(len(actual)))
        reads = sum(i % 9 in (6, 7) for i in range(len(actual)))
        assert 0 <= a.count(3, "TX") - writes <= 1
        assert 0 <= a.count(3, "RX") - reads <= 1
        if variant == "stretch":
            assert w.bus.target.stretches
    payload = {
        "UART_TX": len(uart.words) * 8,
        "UART_RX": a.count(1, "RX") * 8,
        "SPI_TX": len(spi.tx) * 16,
        "SPI_RX": len(spi.rx) * 16,
        "I2C_write": sum(
            x.endswith(" ACK") and i % 9 in (2, 3) for i, x in enumerate(actual)
        )
        * 8,
        "I2C_read": a.count(3, "RX") * 8,
    }
    result = {
        "variant": variant,
        "seconds": round(perf_counter() - start, 3),
        "cycles": cycles,
        "run_cycle": s.e0,
        "phase_q": phase,
        "halt_cycle": s.halt,
        "frames": s.frames,
        "max_gap": max(s.gaps),
        "min_gap": min(s.gaps),
        "first_gap": s.gaps[0],
        "missed_deadlines": sum(dt > 570 for dt in s.gaps),
        "uart_frame_q": [min(periods), max(periods)],
        "fifo_tx_min_max_rx_min_max": a.extremes,
        "demand": a.stats,
        "errors": a.errors,
        "faults": a.faults,
        "trailing": trailing,
        "pending_reports": len(s.sent),
        "payload_bps": {k: round(v * HZ / cycles, 2) for k, v in payload.items()},
        "uart_baud": round(baud, 4),
        "uart_bytes": [len(uart.words), a.count(1, "RX")],
        "spi_words": len(spi.tx),
        "spi_half_q": spi.edges[1][0] - spi.edges[0][0],
        "spi_wire_bps": QHZ // (spi.edges[2][0] - spi.edges[0][0]),
        "spi_edges": len(spi.edges),
        "spi_partial_bits": spi.partial,
        "i2c_sr_count": actual.count("Sr"),
        "i2c_sr_setup_q": ic.sr_setup,
        "i2c_stops": actual.count("P"),
        "i2c_min_q": {
            k: min(v) if v else None
            for k in ("low", "high", "free", "setup", "period", "sr_setup")
            for v in [getattr(ic, k)]
        },
        "i2c_period_max_q": max(ic.period, default=0),
        "i2c_stretches": len(w.bus.target.stretches),
        "i2c_partial": ic.bits,
        "abort_edges": [
            (q - 2 * s.halt, line) for q, line in w.bus.log if q >= 2 * s.halt
        ],
        "i2c_period_mean_q": round(sum(ic.period) / len(ic.period), 3)
        if ic.period
        else None,
    }
    return result, w, s
