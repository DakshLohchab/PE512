"""Raw pin co-verification. Only the serial transcript is available to the host."""

import csv
import gzip
from collections import Counter
from random import Random

from pe512.asm import firmware
from pe512.chip import Chip
from pe512.host import Bus, Scheduler, StreamError, TimingError
from pe512.scenario import CFG, experiment, vectors
from pe512.spec import PAD, Cmd, base, frame, xfer
from tests.test_core import command, load
from verification.spi_replay import (
    PRELOAD,
    check,
    pack,
    request,
    run,
    setup,
    shifted,
    stimulus,
)


class Oracle(Chip):
    def __init__(self, programs=None, cfg=None):
        super().__init__(debug=True)
        for i, prog in enumerate(programs or []):
            load(self, i, list(prog) + [PAD] * (128 - len(prog)))
        for a, v in (cfg or {}).items():
            assert command(self, Cmd.WCFG, a, v) == 0
        self.reply = 0
        self.stim = []
        self.expected = []

    def step(self, *args, **kw):
        pins = super().step(*args, **kw)
        self.stim.append(stimulus(self.s1))
        pull = push = 0
        for event, i, *detail in self.events:
            if event == "attempt":
                if detail[1] >> 12 == 11:
                    pull |= 1 << i
                if detail[1] >> 12 == 12:
                    push |= 1 << i
        row = {
            "request": -2 if self.host_commit is None else self.host_commit,
            "active": self.active,
            "count": self.length,
            "pending": bool(self.read_pending),
            "uo": pins.uo_out & ~4,
            "out": pins.uio_out,
            "oe": pins.uio_oe,
            "reply": self.reply,
            "error": self.error,
            "slot": self.slot,
            "attempt": self.attempt,
            "commit": self.commit,
            "pull": pull,
            "push": push,
            "pulled": self.commit & pull,
            "pushed": self.commit & push,
            "offered": 0,
            "polled": 0,
            "rx_data": 0,
        }
        for k, w in (("pc", 7), ("osr", 16), ("isr", 16)):
            row[k] = pack((getattr(l, k) for l in self.lanes), w)
        for k in ("tx", "rx"):
            row[k + "_counts"] = pack((len(getattr(l, k)) for l in self.lanes), 3)
        if self.grant:
            t, r, _, tx, rx, *_ = self.grant
            row.update(
                offered=tx << t,
                polled=rx << r,
                rx_data=self.reply & 65535,
                credit=4 - len(self.lanes[t].tx),
            )
        self.expected.append(row)
        return pins


class Script(Bus):
    def __init__(self, chip):
        super().__init__(chip)
        self.log = []

    def raw(self, w, **kw):
        value = super().raw(w, **kw)
        assert len(self.commits) == len(self.log) + 1
        self.log.append(
            {
                "index": len(self.log),
                "start": self.last_start,
                "rise": self.last_rise,
                "half": self.half,
                "bits": kw.get("bits", 32),
                "word": w,
                "edge": self.commits[-1],
                "shifted": value,
            }
        )
        return value

    def verify(self, path, label):
        c = self.chip
        image = [PAD if v is None else v for bank in c.banks for v in bank.words]
        trace = list(run(path, setup(c), image, c.stim))
        with gzip.open(path / (label + ".trace.gz"), "wb", compresslevel=5) as out:
            out.write((path / "trace.txt").read_bytes())
        with gzip.open(path / (label + ".stim.gz"), "wb") as out:
            out.write((path / "stim.hex").read_bytes())
        for e, (expected, row) in enumerate(zip(c.expected, trace, strict=True), 1):
            row["request"] = request(row)
            check(path, label, e, expected, row)
        for f in self.log:
            value = shifted(trace, f["start"], f["half"], f["bits"])
            e = f["edge"]
            assert e == (f["rise"] + 1) // 2 + 2 and trace[e - 1]["flags"] & 8
            assert trace[(f["start"] - 1) // 2 - 1]["uo"] & 2
            check(path, label, e, {"shifted": f["shifted"]}, {"shifted": value})
            f.update(shifted=value, reply=trace[e]["reply"])
        with (path / (label + ".csv")).open("w") as stream:
            log = csv.DictWriter(stream, fieldnames=self.log[0], lineterminator="\n")
            log.writeheader()
            log.writerows(self.log)
        return trace


class SerialPlayback:
    """Re-execute reservations using only reconstructed MISO and CS timing."""

    world = None

    def __init__(self, frames):
        run_frame, *rest = frames
        self.frames = iter(rest)
        self.last_start = run_frame["start"]
        self.last_rise = run_frame["rise"]
        self.commits = [run_frame["edge"]]

    def raw(self, w, start=None):
        f = next(self.frames)
        assert (w, start if start is not None else self.last_rise + 26) == (
            f["word"],
            f["start"],
        )
        assert start is None or start >= self.last_rise + 16
        assert f["half"] == 15 and f["bits"] == 32
        self.last_rise = f["rise"]
        self.commits.append((self.last_rise + 1) // 2 + 2)
        return f["shifted"]


def service(path, gap, nops=()):
    label = f"service-{gap}" + ("-nop" if nops else "")
    c = Oracle(
        [firmware(name).image for name in ("uart_tx", "uart_rx", "spi", "i2c")], CFG
    )
    b = Script(c)
    tx, _ = vectors(1)
    for lane in (0, 2, 3):
        for d in tx[lane][:4]:
            assert b.transfer(lane, 0, d, False) == (True, None)
    begin = len(b.log)
    b.half = 15
    try:
        summary, world, sched = experiment(b, ms=1, gap=gap, nops=nops)
    except TimingError as ex:
        assert gap == 571 and str(ex) == "commit gap 571"
    trace = b.verify(path, label)
    frames = b.log[begin:]
    assert frames[0]["word"] == frame(Cmd.RUN, b.tag, 0, 15) and frames[0]["half"] == 15
    playback = SerialPlayback(frames)
    host = Scheduler(tx, frame(0, b.tag))
    try:
        host.run(playback, 1, gap, nops=nops)
    except TimingError as ex:
        assert gap == 571 and str(ex) == "commit gap 571" and host.stopped
        print("PASS 571-cycle host abort", flush=True)
        return {"gap": 571, "abort": True, "edges": len(trace)}
    assert gap != 571 and not host.sent and list(playback.frames) == []
    assert (
        host.rx == sched.rx
        and host.next == sched.next
        and host.received == host.frames - 1
    )
    assert host.gaps == sched.gaps and host.frames >= 96
    assert frames[-2]["word"] == frame(Cmd.HALT, 15) and frames[-1]["word"] == 0
    assert trace[-1]["reply"] == 0 and not trace[-1]["pending"]
    rows = trace[host.e0 - 1 : host.halt - 1]
    blocks = sum(((x["pull"] | x["push"]) & ~x["commit"]).bit_count() for x in rows)
    assert not blocks
    limits = []
    for i in range(4):
        extrema = []
        for k in ("tx_counts", "rx_counts"):
            counts = [x[k] >> (3 * i) & 7 for x in rows]
            extrema.extend((min(counts), max(counts)))
        limits.append(extrema)
    assert limits == summary["fifo_tx_min_max_rx_min_max"]
    summary.pop("seconds")
    summary.update(
        edges=len(trace),
        blocks=blocks,
        seed=512,
        nops=list(nops),
        gaps=host.gaps,
        rx=host.rx,
        spi_tx=world.spi.tx,
        spi_rx=world.spi.rx,
        uart_tx=world.uart.words,
    )
    print(
        "PASS",
        label,
        len(rows),
        host.frames,
        summary["uart_bytes"],
        summary["spi_words"],
        summary["i2c_stops"],
        limits,
        flush=True,
    )
    return summary


class WaitStimulus:
    def __init__(self, e0):
        self.e0 = e0

    def inputs(self, q, pins):
        e = q // 2 - self.e0
        return (int(e >= 498) << 3 | int(e % 8 == 4) << 4, 0)

    def after(self, q, pins):
        pass


def collisions(path):
    evidence = {}
    for t, r in ((0, 0), (2, 0), (0, 2), (2, 2), (4, 4), (4, 2), (4, 0)):
        for repeat in [False, True] if (t, r) == (4, 2) else [False]:
            c = Oracle(
                [
                    [0x5080, 0xB000, 1],
                    [],
                    [0xA021, 0xC000] * r + [0xA021, 0x5080, 0xC000, 1],
                ]
            )
            bus = Script(c)
            bus.half = 15
            for w in PRELOAD[:t]:
                assert bus.transfer(0, 0, w, False) == (True, None)
            bus.issue(Cmd.RUN, d=5)
            e0 = bus.commits[-1]
            bus.world = WaitStimulus(e0)
            assert bus.raw(0xD4C8BEEF, start=2 * e0 + 22) == bus.pending
            assert bus.commits[-1] == e0 + 502
            # Shift the report out before making a retry decision.
            reply = bus.raw(0)
            assert bool(reply & 0x800000) == (t < 4) and bool(reply & 0x400000) == (
                r > 0
            )
            retry = 0
            if t == 4 or r == 0:
                retry = xfer(5, 0, 2, 0xBEEF if t == 4 else None, r == 0 or repeat)
                assert bus.raw(retry) == 0
                retried = bus.raw(0)
                assert (retried >> 22) & 3 == 2 * (t == 4) + int(r == 0 or repeat)
            label = f"collision-{t}-{r}-{int(repeat)}"
            rows = bus.verify(path, label)
            x = rows[e0 + 501]
            assert (x["pull"], x["push"], x["pulled"], x["pushed"]) == (
                1,
                4,
                int(t > 0),
                4 * int(r < 4),
            )
            assert x["pop"] == 0x1111 * int(t > 0) and x["credit"] == 4 - (
                t + (t < 4) - (t > 0)
            )
            if (t, r) == (4, 2):
                assert reply & 65535 == 0 and retried & 65535 == int(repeat)
                assert rows[-1]["rx_counts"] == (3 - 1 - int(repeat)) << 6
            evidence[label] = {
                "edge": x,
                "retry": retry,
                "remaining_rx2": rows[-1]["rx_counts"] >> 6,
            }
    print(
        "PASS real simultaneous PULL/PUSH, partial retries and unsafe repeat control",
        flush=True,
    )
    return evidence


def directed(path):
    c = Oracle(
        [[0x8125, 0x8005, 0x1000], [0x5080], [0x8127, 0x8007, 0x1000], [0x5080]],
        {4: 0xC1, **{base(i) + 2: 3 for i in range(4)}},
    )
    b = Script(c)
    b.issue(Cmd.RA, 0, value=0x8125)
    b.issue(Cmd.RB, 1, value=0x8007)
    b.issue(Cmd.RA, 2, value=0x1000)
    b.half = 15
    b.issue(Cmd.RUN, d=15)
    e0 = b.commits[-1]
    b.raw(0xD4C8BEEF, bits=31, start=2 * e0 + 12)
    b.raw(0xDA400001)
    b.raw(0)
    rows = b.verify(path, "turnaround")
    x = rows[e0 : e0 + 10]
    assert x[6]["events"] == 0x2A80
    assert x[7]["words"] == 0x10001000 and x[7]["successor"] == 0
    assert x[8]["addr"] == 0 and x[8]["mem_en"] == 3
    assert x[9]["uo"] >> 3 == 5 and x[9]["writes"] == 5
    print("PASS A/B/A, E7 dual timeout to E10 dual HIGH", flush=True)
    return x


def random_traffic(path, seed=270512):
    rng = Random(seed)
    c = Oracle([[0xA021, 0xC000, 0xB000, 0x1000]] * 4)
    b = Script(c)
    b.half = 15
    b.issue(Cmd.RUN, d=15)
    b.world = WaitStimulus(b.commits[-1])
    # Repeated polls before any TX supply guarantee an empty RX request.
    for tag in range(3):
        b.raw(xfer(tag, 0, 0))
    for i in range(128):
        b.half = 60 if i % 16 < 2 else 15
        t, r = rng.randrange(4), rng.randrange(4)
        w = xfer(
            i % 16,
            t,
            r,
            rng.getrandbits(16) if rng.randrange(4) else None,
            bool(rng.randrange(2)),
        )
        if i % 13 == 0:
            w |= 1 << 16
        bits = rng.choice([0, 1, 30, 31, 33, 48, 64, 96]) if i % 9 == 0 else 32
        if bits == 0:
            b.half = 15
        b.raw(w, bits=bits, start=b.q + 18 + rng.randrange(2))
    b.raw(0)
    rows = b.verify(path, f"random-{seed}")
    coverage = Counter()
    for f in b.log[1:-1]:
        x = rows[f["edge"] - 1]
        coverage[f"half{f['half']}-phase{f['start'] % 2}"] += 1
        if x["flags"] & 3:
            coverage["length" if x["flags"] & 2 else "field"] += 1
            assert not (x["offered"] or x["polled"])
            continue
        for k, bit in (("offered", 23), ("polled", 22)):
            if f["word"] >> bit & 1:
                coverage[k + ("-yes" if x[k] else "-no")] += 1
        coverage[f"grants{int(bool(x['offered']))}{int(bool(x['polled']))}"] += 1
    for lane in range(4):
        for kind in ("offered", "pulled", "pushed", "polled"):
            coverage[f"{kind}{lane}-wraps"] = (
                sum((x[kind] >> lane) & 1 for x in rows) // 4
            )
    required = ["length", "field", "grants00", "grants01", "grants10", "grants11"]
    required += [f"half{h}-phase{p}" for h in (15, 60) for p in range(2)]
    required += [f"{kind}-{v}" for kind in ("offered", "polled") for v in ("yes", "no")]
    assert all(coverage[k] for k in required) and min(coverage.values()) > 0, coverage
    print("PASS seeded", seed, coverage, flush=True)
    return {"seed": seed, "edges": len(rows), "coverage": coverage}


def host_controls():
    tx, _ = vectors(1)
    # Report 0 funds slot 3, but cannot have affected slot 2.
    s = Scheduler(tx)
    s.build(0)
    s.build(1)
    s.receive(-1, 0)
    assert s.build(2) & 0x800000 == 0
    s.receive(0, 4 << 19)
    assert s.build(3) & 0x800000
    s.receive(1, 1 << 24)
    s.build(4)
    s.receive(2, 2 << 24 | 4 << 19)
    assert s.free[2] == 3
    # Slots 5 and 6 are both reserved before report 4.
    s.build(5)
    s.receive(3, 3 << 24 | 1 << 23 | 3 << 19)
    s.build(6)
    assert all(s.sent[i][2] for i in (5, 6))
    # Slot 4 uses I. Exercise two same-queue deductions at S slot 5
    # with an explicit reservation fixture as well.
    s = Scheduler(tx)
    s.received = 4
    s.sent = {i: (2, 2, True) for i in (5, 6, 7)}
    s.receive(5, 5 << 24 | 1 << 23 | 3 << 19)
    assert s.free[2] == 1
    errors = {}
    for name, n, value in [
        ("duplicate", -1, 0),
        ("missing", 1, 1 << 24),
        ("status", 0, 1 << 28),
        ("tag", 0, 1 << 24),
        ("credit", 0, 5 << 19),
        ("missing-run", -1, 1),
    ]:
        s = Scheduler(tx)
        s.build(0)
        if name != "missing-run":
            s.receive(-1, 0)
        try:
            s.receive(n, value)
        except StreamError as error:
            errors[name] = str(error)
        assert s.stopped and name in errors
        try:
            s.build(1)
        except StreamError:
            pass
        else:
            raise AssertionError("continued aborted stream")
    print("PASS reservations, duplicate/missing/status/tag/credit and abort")
    return errors
