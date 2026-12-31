"""Deterministic capture for differential runs. Independently decoded by wires.py."""

import subprocess
from contextlib import nullcontext
from copy import deepcopy
from unittest.mock import patch

from sim import OUT, PROBE, ROOT, ct, digest, observed, pack, save, struct, window

from pe512 import scenario
from pe512.asm import firmware
from pe512.host import Bus, TimingError
from pe512.spec import Cmd, Status
from verification.controller_service import Margin

PROGRAMS = ["uart_tx", "uart_rx", "spi", "i2c"]
VECTORS = scenario.vectors
LONG = "a26757de0ae7fdb07e2155b8d30f7ea22cf393d3cc4cb133467eb8257c560503"


class Extended(ct.Model):
    def __init__(self):
        super().__init__()
        self.checks = bytearray()

    def step(self, *a, **kw):
        active = self.running
        if active:
            (la, pa), (lb, pb) = (x.prime for x in self.banks)
            address = (la & 1) << 7 | pa | (lb & 1) << 15 | pb << 8
            a0, a1 = (x.returned for x in self.banks)
            tags = words = 0
            if a0:
                tags = 3 << 18 | a0[0] << 14 | a1[0] << 16 | a0[1] | a1[1] << 7
                words = a0[2] | a1[2] << 16
            u, v, w, x = self.lanes
            pc = u.pc | v.pc << 7 | w.pc << 14 | x.pc << 21
        p = super().step(*a, **kw)
        if active and self.running:
            self.checks.extend(
                struct.pack(
                    "<IIIHHQQ",
                    pc,
                    tags,
                    words,
                    address,
                    u.delay | v.delay << 4 | w.delay << 8 | x.delay << 12,
                    u.osr | v.osr << 16 | w.osr << 32 | x.osr << 48,
                    u.isr | v.isr << 16 | w.isr << 32 | x.isr << 48,
                )
            )
        return p


class Recording(ct.Replay):
    def __init__(self):
        Bus.__init__(self, Extended())
        self.log = []
        self.drives = bytearray()
        self.reset_chip(1)
        self.half = 15

    def drive(self, t, v):
        self.drives.extend(struct.pack("<IB", t, v))
        super().drive(t, v)


def boot(ms, seed):
    b = Recording()
    tx, _ = VECTORS(ms, seed)
    b.boot(
        [firmware(k) for k in PROGRAMS], scenario.CFG, {i: tx[i][:4] for i in (0, 2, 3)}
    )
    assert b.words_written == b.words_compared == 512
    return b


def record(b, ms, seed, variant, gap, nops, label):
    start = b.q
    print("BEGIN", label, flush=True)
    with (
        patch.object(scenario, "SEED", seed),
        patch.object(scenario, "vectors", lambda ms: VECTORS(ms, seed)),
        patch("pe512.host.Random", Margin) if label == "margin" else nullcontext(),
    ):
        try:
            s, world, host = scenario.experiment(b, ms, gap, variant, nops=nops)
        except TimingError as exc:
            assert gap == 571 and str(exc) == "commit gap 571"
            assert b.commits[-1] - b.commits[-2] == 571
            ct.check(b, label, OUT)
            save("abort", {"expected": str(exc), "edges": b.commits[-2:]})
            return
    s.pop("seconds")
    assert not s["missed_deadlines"] and not s["pending_reports"]
    assert not any(d["misses"] for d in s["demand"].values())
    assert (
        b.chip.error
        == {"normal": 0, "nack": 512, "timeout": 0x2200, "stretch": 0}[variant]
    )
    cutoff = b.chip.cycle
    b.world = b.observe = None
    if ms == 30:
        assert (
            s["cycles"],
            s["uart_bytes"],
            s["spi_words"],
            s["spi_partial_bits"],
            s["i2c_stops"],
            cutoff,
        ) == (1800685, [345, 345], 1875, 11, 50, 3847344)
        assert len(host.rx[2]) == 1874 and world.spi.rx[-1] == 0x95B8
        b.issue(Cmd.RX, 2, value=0x95B8)
        b.issue(Cmd.RX, 2, status=Status.EMPTY)
        b.flush()
    elif ms == 10 and seed == 512:
        assert (s["cycles"], s["uart_bytes"], s["spi_words"]) == (
            600655,
            [115, 115],
            625,
        )
    # Capture the unextended binary schema first, including independent RTL queue checks.
    try:
        rows, trace = ct.check(b, label, OUT)
    except (AssertionError, subprocess.CalledProcessError):
        observed(b, label, host.e0)
        raise
    original = digest(memoryview(trace)[: 112 * cutoff])
    if ms == 30:
        assert original == LONG
        assert [(x[5], x[7]) for x in rows[-3:]] == [
            (0x6B020000, 0),
            (0x6C020000, 0xB0295B8),
            (0, 0x5C020000),
        ]
    del trace
    c = b.chip
    lo, hi = host.e0, host.halt
    pins, extra = observed(b, label, lo)
    assert len(c.checks) == 32 * (hi - lo - 1)
    empty = [None] * 4
    leads = [[] for _ in range(4)]
    samples = bytearray()
    # Compare every meaningful tag and instruction, and the pre-PC and post-shifters.
    for dt in range(hi - lo):
        i = 36 * dt
        j = (lo + dt - 1) * 112
        pc, tags, _words, addr, delay, osr, isr, actions = PROBE.unpack_from(extra, i)
        if dt:
            expected = c.checks[32 * (dt - 1) : 32 * dt]
            if dt == 1:  # prime, no returning instruction
                assert (tags >> 18) & 3 == 0
                expected[4:12] = extra[i + 4 : i + 12]
            actual = extra[i : i + 32]
            actual[6] &= 15
            actual[7] = 0
            if dt == 1:
                expected[6:8] = actual[6:8]
            if expected != actual:
                save(
                    label + "-probe-first",
                    {
                        "edge": dt + lo,
                        **window("pins", pins, 5, dt + lo),
                        **window("model", c.checks, 32, dt),
                        **window("rtl", extra, 36, dt + 1),
                    },
                )
            assert expected == actual, (label, dt, actual.hex(), expected.hex())
        counts = struct.unpack_from("<I", c.trace, j + 16)[0]
        if (actions >> 24) != ((actions >> 16) & 255):
            raise AssertionError(("FIFO block", dt))
        for l in (0, 2, 3):
            if actions >> (16 + l) & 1:
                if empty[l] is not None:
                    out, refill = empty[l]
                    assert refill is not None
                    leads[l].append([out, refill, dt, dt - refill])
                    empty[l] = None
                if not (counts >> (3 * l) & 7):
                    empty[l] = [dt, None]
            if actions >> (8 + l) & 1 and empty[l] and empty[l][1] is None:
                empty[l][1] = dt
        if ms == 10:
            # Lane 3 occupies the high byte of B's address space on odd fetches.
            # Compare the low three lanes even on cycles with no instruction commit.
            k = (lo + dt - 1) * 5
            samples.extend(
                (pins[k] & 24, pins[k + 2] & 120, pins[k + 3] & 252, pins[k + 4] & 252)
            )
            samples.extend(
                struct.pack(
                    "<IIIIHQQ",
                    pc & 0x1FFFFF,
                    actions & 0x77777777,
                    addr if not addr & 0x8000 else addr & 255,
                    (tags & 0xFC07F) | (tags & 0x3F80 if not tags & 0x10000 else 0),
                    delay & 4095,
                    osr & 0xFFFFFFFFFFFF,
                    isr & 0xFFFFFFFFFFFF,
                )
            )
            samples.extend(c.trace[j + 48 : j + 96])
            samples.extend(
                struct.pack(
                    "<I", struct.unpack_from("<I", c.trace, j + 28)[0] & 0x77777777
                )
            )
    if label == "margin":
        assert [7684, 8403, 8644, 241] in leads[2]
    if ms == 10:
        ref = ROOT / f"isolation-{seed}.bin"
        if variant == "normal":
            ref.write_bytes(samples)
        else:
            other = ref.read_bytes()
            if samples != other:
                pos = next(k for k, (a, v) in enumerate(zip(samples, other)) if a != v)
                raise AssertionError(
                    ("peer divergence", pos // (len(samples) // (hi - lo)), pos)
                )
    s.update(
        seed=seed,
        ms=ms,
        start_q=start,
        cutoff=cutoff,
        prefix=original,
        pin_sha=digest(pins),
        probe_sha=digest(extra),
        peer_sha=digest(samples) if samples else None,
        leads=leads,
        open_empty=empty,
        nops=list(nops),
        phase=17,
        probed=hi - lo - 1,
        tx_data=host.next,
        rx_data=host.rx,
    )
    # Exact q drive history plus settled core captures and compact event transitions.
    pack(ROOT / (label + ".pins.gz"), pins)
    pack(ROOT / (label + ".drive.gz"), b.drives)
    pack(ROOT / (label + ".probe.gz"), extra)
    pack(ROOT / (label + ".state.gz"), memoryview(c.trace)[112 * (lo - 1) : 112 * hi])
    save(label, s)
    print("PASS probes", label, hi - lo, original, s["peer_sha"], flush=True)


def main(group):
    if group == "short":
        b = boot(1, 512)
        for label, g, n in [
            ("540", 540, ()),
            ("570", 570, ()),
            ("vary", "vary", ()),
            ("nop", 570, range(0, 100, 24)),
            ("margin", "vary", (12,)),
            ("571", 571, ()),
        ]:
            record(deepcopy(b), 1, 512, "normal", g, n, label)
    elif group == "long":
        record(boot(30, 512), 30, 512, "normal", "vary", (), "long")
    else:
        seed = int(group)
        b = boot(10, seed)
        for v in ("normal", "stretch", "nack", "timeout"):
            record(deepcopy(b), 10, seed, v, "vary", (), f"{seed}-{v}")


if __name__ == "__main__":
    import sys

    main(sys.argv[1])
