"""Observe one real SRAM port and compare settled intents and retired state."""

import csv
import json
import os
from collections import Counter
from pathlib import Path
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

from pe512.asm import assemble, firmware
from pe512.chip import Chip
from pe512.spec import Cmd, base, frame, xfer
from tests.test_core import command, load

OUT = Path(os.environ["PAIR_OUT"])
BANK = int(os.environ["PAIR_BANK"])
LO = 2 * BANK
WIDTH = {
    "pc": 7,
    "frac": 8,
    "count": 8,
    "delay": 4,
    "age": 16,
    "enabled": 1,
    "blocked": 1,
    "done": 1,
    "fault": 1,
    "x": 8,
    "y": 8,
    "osr": 16,
    "isr": 16,
}
EVENTS = [
    "slot",
    "tick",
    "attempt",
    "commit",
    "block_evt",
    "done_evt",
    "fault_evt",
    "timeout_evt",
    "stop_evt",
    "pull_req",
    "push_req",
    "pin_write",
]


def read(d, key):
    v = getattr(d, key).value
    assert v.is_resolvable, f"unknown {key}={v}"
    return int(v)


def pack(pair, width=16):
    return pair[0] | (pair[1] << width)


def split(word, i, width):
    return word >> (i * width) & ((1 << width) - 1)


def physical(prime):
    return (prime[0] % 2) * 128 + prime[1] if prime else 0


def compare(label, edge, expected, actual):
    for field, value in expected.items():
        if value != actual[field]:
            message = (
                f"{label} E{edge} {field} expected={value} observed={actual[field]}"
            )
            (OUT / "first.json").write_text(
                json.dumps(
                    {
                        "message": message,
                        "bank": BANK,
                        "expected": expected,
                        "observed": actual,
                    },
                    indent=2,
                )
            )
            raise AssertionError(message)


class Bench:
    def __init__(self, d):
        self.d = d
        self.p = d.pair

    async def drive(self, **values):
        await FallingEdge(self.d.clk)
        for name, value in values.items():
            getattr(self.d, name).value = value
        await Timer(4, unit="ns")

    async def rise(self):
        await RisingEdge(self.d.clk)
        await ReadOnly()

    async def setup(
        self,
        programs,
        *,
        div=(256, 256),
        limits=(0, 0),
        owner=0,
        mask=3,
        jp=(0, 0),
        readback=False,
        prefill=(),
    ):
        d, p = self.d, self.p
        self.c = c = Chip(debug=True)
        images = [assemble(s).image if isinstance(s, str) else s for s in programs]
        self.wraps = Counter()
        cfg = {4: LO + owner + 1}
        for i, image in enumerate(images):
            load(c, LO + i, image)
            b = base(LO + i)
            cfg.update({b: div[i], b + 1: jp[i], b + 2: limits[i]})
        for a, value in cfg.items():
            assert command(c, Cmd.WCFG, a, value) == 0
        await self.drive(
            rst_n=0,
            ena=1,
            run=0,
            halt=0,
            mask=mask,
            raw=0,
            div=pack(div),
            jp=pack(jp, 5),
            wait_max=pack(limits),
            owner=cfg[4],
            host_req=0,
            host_write=0,
            host_addr=0,
            host_wdata=0,
            offer=0,
            poll=0,
            tx_data=0,
            flush=0,
        )
        await self.rise()
        assert read(p, "running") == read(d, "error") == read(d, "tx") == 0
        for i, image in enumerate(images):
            for j, w in enumerate(image):
                addr = 128 * i + j
                await self.drive(
                    rst_n=1, host_req=1, host_write=1, host_addr=addr, host_wdata=w
                )
                assert [
                    read(p, k)
                    for k in (
                        "mem_en",
                        "mem_we",
                        "mem_addr",
                        "mem_wdata",
                        "host_valid",
                        "slot_valid",
                    )
                ] == [1, 1, addr, w, 0, 0]
                await self.rise()
        if readback:
            words = [w for image in images for w in image]
            assert len(words) == 256
            for j in range(257):
                await self.drive(host_req=int(j < 256), host_write=0, host_addr=j % 256)
                assert read(p, "host_valid") == int(j > 0) and not read(p, "slot_valid")
                assert read(p, "mem_en") == int(j < 256) and not read(p, "mem_we")
                if j < 256:
                    assert read(p, "mem_addr") == j
                if j:
                    assert (read(p, "host_tag"), read(p, "host_word")) == (
                        j - 1,
                        words[j - 1],
                    )
                await self.rise()
        for i, w in prefill:
            await self.drive(host_req=0, offer=1 << i, tx_data=w << (16 * i))
            assert read(p, "offered") == 1 << i and command(c, Cmd.TX, LO + i, w) == 0
            await self.rise()
        await self.start(mask)

    async def start(self, mask):
        # A zero local mask represents an accepted RUN in the opposite bank.
        if not mask:
            load(self.c, LO ^ 2, "DONE")
        assert command(self.c, Cmd.RUN, d=(mask << LO) or (1 << (LO ^ 2))) == 0
        await self.drive(
            host_req=0, host_write=0, run=1, mask=mask, offer=0, poll=0, flush=0, halt=0
        )
        assert not any(read(self.p, k) for k in ("slot_valid", "mem_en", *EVENTS))
        await self.rise()
        assert read(self.p, "running") == 1 and read(self.p, "prime_addr") == 0
        assert read(self.p, "enabled") == mask and not read(self.d, "tx")

    async def edge(self, label, n, raw=0, halt=0, *, offer=None, poll=None):
        d, p, c = self.d, self.p, self.c
        t, w = offer if offer is not None else (0, 0)
        r = poll or 0
        await self.drive(
            run=0,
            raw=raw,
            halt=halt,
            offer=int(offer is not None) << t,
            poll=int(poll is not None) << r,
            tx_data=w << (16 * t),
        )
        b = c.banks[BANK]
        tag = None if halt else b.returned
        valid = read(p, "slot_valid")
        actual = {
            "sample": read(d, "s2"),
            "slot_valid": valid,
            "mem_en": read(p, "mem_en"),
            "mem_we": read(p, "mem_we"),
            "host_valid": read(p, "host_valid"),
        }
        actual["mem_addr"] = read(p, "mem_addr") if actual["mem_en"] else -1
        for key, sig in zip(
            ("tag_lane", "tag_pc", "word"), ("slot_lane", "slot_pc", "slot_word")
        ):
            actual[key] = read(p, sig) if valid else -1
        actual.update({k: read(p, k) for k in EVENTS})
        actual["successor"] = read(p, "successor_pc")
        active = c.running and not halt
        lane, pc, word = tag or (-1, -1, -1)
        expected = {
            "sample": c.s2 >> 3 & 1,
            "slot_valid": int(bool(tag)),
            "mem_en": int(active),
            "mem_we": 0,
            "host_valid": 0,
            "mem_addr": physical(b.prime) if active else -1,
            "tag_lane": lane,
            "tag_pc": pc,
            "word": word,
        }
        old = c.lanes[LO : LO + 2]
        before = [
            {
                "tx": list(l.tx),
                "rx": list(l.rx),
                "isr": l.isr,
                "osr": l.osr,
                "blocked": l.blocked,
                "live": l.enabled and not l.done and not l.fault,
            }
            for l in old
        ]
        if valid:
            assert actual["tag_pc"] == split(read(p, "pc"), actual["tag_lane"] & 1, 7)
        if halt or offer is not None or poll is not None:
            # Complete a decoded request on this edge. Keep both data stages intact.
            c.active, c.history, c.length = True, 0, 32
            c.shift = (
                frame(Cmd.HALT)
                if halt
                else xfer(0, LO + t, LO + r, w if offer else None, poll is not None)
            )
        c.step(4 | (raw << 3))
        lanes = c.lanes[LO : LO + 2]
        for k in EVENTS[:4]:
            expected[k] = (getattr(c, k) >> LO) & 3
        a, m = expected["attempt"], expected["commit"]
        l = lanes[lane & 1]
        op = word >> 12
        fault = a * int(l.fault)
        done = m * int(l.done)
        expected.update(
            block_evt=a * int(l.blocked),
            done_evt=done,
            fault_evt=fault,
            timeout_evt=fault
            * int(op == 5 and any(e[0] == "timeout" for e in c.events)),
            stop_evt=fault | done,
            pull_req=a * int(word & 0xF0FF == 0xB000),
            push_req=a * int(word & 0xF0FF == 0xC000),
            pin_write=m * int(op in (8, 9)),
            successor=l.pc if tag else 0,
        )
        if actual["pin_write"]:
            actual.update({k: read(p, k) for k in ("pin_id", "pin_mode", "pin_owner")})
        if expected["pin_write"]:
            mode = (
                (word >> 5) & 3
                if op == 8
                else (before[lane & 1]["osr"] >> (15 if word & 32 else 0)) & 1
            )
            expected.update(pin_id=word & 31, pin_mode=mode, pin_owner=lane)
        # Old heads and grants are meaningful before the edge. Consume no
        # payload from an empty queue, even when a writer has been accepted.
        for k in ("offered", "polled", "pulled", "pushed", "tx_next", "rx_next"):
            actual[k] = read(p, k)
        expected.update(
            offered=int(offer is not None and len(before[t]["tx"]) < 4) << t,
            polled=int(poll is not None and bool(before[r]["rx"])) << r,
            pulled=m & expected["pull_req"],
            pushed=m & expected["push_req"],
        )
        for q in ("tx", "rx"):
            expected[q + "_next"] = pack([len(getattr(l, q)) for l in lanes], 3)
            counts = read(p, q + "_count")
            for i in range(2):
                queue = before[i][q]
                assert split(counts, i, 3) == len(queue)
                if queue:
                    head = getattr(p, q + "_head").value[16 * i + 15 : 16 * i]
                    assert head.is_resolvable and int(head) == queue[0]
        if actual["push_req"]:
            actual["push_data"] = split(read(p, "push_data"), lane & 1, 16)
        if expected["push_req"]:
            expected["push_data"] = before[lane & 1]["isr"]
        await self.rise()
        actual.update(
            running=read(p, "running"),
            prime=read(p, "prime_addr"),
            tx=read(d, "tx"),
            error=read(d, "error"),
        )
        expected.update(
            running=int(c.running),
            prime=physical(b.prime),
            tx=c.fixed & 1,
            error=c.error,
        )
        for k, width in WIDTH.items():
            v = read(p, k)
            for i, name in enumerate(("even", "odd")):
                actual[name + "_" + k] = split(v, i, width)
                expected[name + "_" + k] = int(getattr(lanes[i], k))
        for q in ("tx", "rx"):
            actual[q + "_count"] = read(p, q + "_count")
            expected[q + "_count"] = expected[q + "_next"]
        compare(label, n, expected, actual)
        assert read(d, "s1") == c.s1 >> 3 & 1 and read(d, "s2") == c.s2 >> 3 & 1
        for i in range(2):
            actual["queues" + str(i)] = self.contents(i)
            assert actual["queues" + str(i)] == (tuple(lanes[i].tx), tuple(lanes[i].rx))
        if label.startswith("seed"):
            self.measure(before, actual, t if offer else None, poll)
        return actual

    def contents(self, i):
        queues = []
        for name in ("tx", "rx"):
            fifo = getattr(self.p.lanes[i], name)
            start = read(fifo, "read_ptr")
            depth = read(fifo, "count")
            assert read(fifo, "write_ptr") == ((start + depth) % 4)
            words = []
            for offset in range(depth):
                v = fifo.words[(start + offset) % 4].value
                assert v.is_resolvable
                words.append(int(v))
            queues.append(tuple(words))
        return tuple(queues)

    def measure(self, before, row, offer, poll):
        for i, counts in enumerate(self.cover):
            bit = 1 << i
            counts["edges"] += 1
            live = bool(row["slot"] & bit and before[i]["live"])
            counts["live_slots"] += int(live)
            counts["idle_edges"] += int(not live)
            counts["terminal_slots"] += int(bool(row["slot"] & bit) and not live)
            counts["divider_holds"] += int(live and not row["tick"] & bit)
            counts["delay_holds"] += int(
                bool(row["tick"] & bit) and not row["attempt"] & bit
            )
            counts["retries"] += int(
                before[i]["blocked"] and bool(row["attempt"] & bit)
            )
            counts["retry_commits"] += int(
                before[i]["blocked"] and bool(row["commit"] & bit)
            )
            for k in EVENTS + ["offered", "polled", "pulled", "pushed"]:
                counts[k] += int(bool(row[k] & bit))
            for k in ("offered", "polled", "pulled", "pushed"):
                if row[k] & bit:
                    self.wraps[i, k] += 1
                    counts[k + "_wrap"] += int(self.wraps[i, k] % 4 == 0)
            for q, host, req, limit in (
                ("tx", offer, "pull_req", 0),
                ("rx", poll, "push_req", 4),
            ):
                if host == i and row[req] & bit:
                    counts[q + "_collision"] += 1
                    if len(before[i][q]) == limit:
                        counts[q + "_boundary"] += 1


def reference_rows():
    with Path("build/phase25/expected.csv").open() as f:
        rows = [
            {k: int(v) for k, v in row.items()}
            for row in csv.DictReader(f)
            if int(row["bank"]) == BANK
        ]
    assert len(rows) == 171
    return rows


async def golden(bench):
    rows = reference_rows()
    with (
        (OUT / "observed.csv").open("w") as f,
        (OUT / "diagnostic.csv").open("w") as trace,
    ):
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        diagnostic = csv.DictWriter(
            trace,
            fieldnames=[
                "bank",
                "case",
                "edge",
                "sample",
                "mem_addr",
                "tag_lane",
                "tag_pc",
                "word",
                "commit",
                "successor",
                "prime",
                "even_pc",
                "odd_pc",
                "odd_age",
                "tx",
                "error",
            ],
            extrasaction="ignore",
            lineterminator="\n",
        )
        diagnostic.writeheader()
        for j, row in enumerate(rows):
            case, n = divmod(j, 19)
            n += 1
            assert (case, n) == (row["case"], row["edge"])
            if n == 1:
                await bench.setup(
                    (firmware("phase0").image, "WAIT 0 1\nDONE"),
                    div=(row["div_even"], row["div_odd"]),
                    limits=(0, row["limit"]),
                    readback=True,
                )
                last, changes, even = 0, [], []
            got = await bench.edge(f"case{case}", n, row["raw"], row["halt"])
            got.update(
                bank=BANK,
                case=case,
                edge=n,
                raw=read(bench.d, "raw"),
                halt=read(bench.p, "halt"),
                div_even=read(bench.p, "div") & 65535,
                div_odd=read(bench.p, "div") >> 16,
                limit=read(bench.p, "wait_max") >> 16,
            )
            compare(f"csv{case}", n, row, got)
            writer.writerow({k: got[k] for k in row})
            if got["tx"] != last:
                changes.append(n)
                last = got["tx"]
            if case in (0, 1):
                even.append(
                    tuple(v for k, v in got.items() if k.startswith("even_"))
                    + tuple(got[k] & 1 for k in EVENTS)
                    + (last,)
                )
                if 5 <= n <= 10:
                    diagnostic.writerow(got)
                if n == 7:
                    assert (
                        got["attempt"] == 2 and got["mem_addr"] == 2 and got["running"]
                    )
                    assert got["even_pc"] == 2 and got["odd_pc"] == case
                    assert got["error"] == (0 if case else 0x880 << (2 * BANK))
                if n == 8:
                    assert (
                        got["tag_lane"],
                        got["tag_pc"],
                        got["word"],
                        got["commit"],
                    ) == (LO, 2, 0x1000, 1)
                    assert (
                        got["mem_addr"] == 128 + case
                        and got["successor"] == got["prime"] == got["even_pc"] == 0
                    )
                if n == 9:
                    assert (
                        got["mem_addr"] == 0
                        and read(bench.p, "slot_valid")
                        and read(bench.p, "slot_lane") == LO
                        and read(bench.p, "slot_pc") == 0
                    )
                if n == 10:
                    assert (got["word"], got["pin_id"], got["pin_mode"], got["tx"]) == (
                        0x8125,
                        5,
                        1,
                        1,
                    )
            if n == 19:
                if case in (0, 1, 2, 3, 7, 8):
                    assert changes == [2, 6, 10, 14, 18]
                if case == 0:
                    reference = even
                if case == 1:
                    assert even == reference
    print(f"PASS golden bank={BANK} rows=171")


async def collisions(b):
    # First PULL is simultaneous with an offer. Fifth PUSH has a nonzero
    # ISR and coincides with the first poll, at old occupancy four.
    prog = "PULL\n" + "IN 0 RIGHT\nPUSH\n" * 5 + "DONE"
    for i in range(2):
        programs = ["JMP 0"] * 2
        programs[i] = prog
        await b.setup(programs)
        for n in range(1, 35):
            e = n - i
            got = await b.edge(
                f"collision{i}",
                n,
                raw=1,
                offer=(i, 0x8123) if e == 2 else None,
                poll=i if e == 24 or 27 <= e <= 30 else None,
            )
            if e in (2, 24):
                assert got["block_evt"] == 1 << i
                assert got["offered" if e == 2 else "polled"] == 1 << i
                assert got["even_isr" if i == 0 else "odd_isr"] == (
                    0x8000 if e == 24 else 0
                )
            if e in (4, 26):
                assert got["pulled" if e == 4 else "pushed"] == 1 << i
        assert b.contents(i) == ((), ())
    # Both queues survive HALT and RUN. Flush just one selected pair.
    await b.setup(["PUSH\nJMP 0"] * 2, prefill=[(0, 45), (1, 76)])
    for n in range(1, 5):
        await b.edge("preserve", n, halt=int(n == 4))
    await b.start(3)
    await b.edge("restart", 1)
    await b.edge("restart", 2, halt=1)
    for i in range(2):
        assert b.contents(i) == ((45 + 31 * i,), (0,))
    await b.drive(halt=0, flush=1)
    await b.rise()
    assert b.contents(0) == ((), ()) and b.contents(1) == ((76,), (0,))
    await b.drive(flush=2)
    await b.rise()
    assert b.contents(1) == ((), ())


async def directed(b):
    for mask in range(4):
        await b.setup(["JMP 0"] * 2, mask=mask)
        for n in range(1, 17):
            await b.edge(f"mask{mask}", n)
    wrap = [0x107F] + [0xF000] * 126 + [0]
    await b.setup([wrap, "NOP [15]\nDONE"], div=(256, 65535))
    for n in range(1, 1026):
        got = await b.edge("wrap", n)
        if n == 4:
            assert got["even_pc"] == 0
        if n == 513:
            assert got["odd_count"] == 255 and got["odd_frac"] == 254
    for end in ("DONE", "FAULT"):
        await b.setup(
            ["PIN TX HIGH\n" + end, "PULL\nOUT TX RIGHT"], prefill=[(1, 0x5123)]
        )
        for n in range(1, 9):
            got = await b.edge(end, n)
            assert got["tx"] == int(2 <= n < 4)
        assert got["odd_fault"] and got["odd_osr"] == 0x5123
    # Exercise resets with both FIFO directions occupied and a pending tag.
    for control in ("rst_n", "ena"):
        await b.setup(["PUSH\nPULL"] * 2, prefill=[(0, 0x1234), (1, 0x5678)])
        for n in range(1, 4):
            await b.edge(control, n)
        assert read(b.p, "tx_count") == read(b.p, "rx_count") == 9
        await b.drive(**{control: 0}, offer=3, poll=3)
        assert not any(
            read(b.p, k)
            for k in (
                *EVENTS,
                "offered",
                "polled",
                "pulled",
                "pushed",
                "tx_next",
                "rx_next",
                "mem_en",
                "slot_valid",
            )
        )
        await b.rise()
        assert not any(
            read(b.p, k) for k in ("tx_count", "rx_count", "running", "enabled")
        )
        assert b.contents(0) == b.contents(1) == ((), ())
    # Illegal direct and output indices cannot cause an unqualified access.
    await b.setup([[0x501F] + [0xF000] * 127, [0x803F] + [0xF000] * 127])
    for n in range(1, 6):
        got = await b.edge("invalid", n)
    assert got["even_fault"] and got["odd_fault"] and not got["tx"]
    # JP 17 sees low while direct logical input zero is high.
    await b.setup(["NOP\nJP 3 0\nFAULT\nDONE", "IN 0 LEFT\nDONE"], jp=(17, 0))
    for n in range(1, 9):
        got = await b.edge("jp", n, raw=1)
    assert got["even_done"] and got["odd_isr"] == 1


async def isolation(b):
    neighbors = [
        "SETX 4\nDJX 1\nJMP 0",
        "WAIT 0 1",
        "PULL",
        "PUSH\nJMP 0",
        "DONE",
        "FAULT",
    ]
    for i in range(2):
        for j, neighbor in enumerate(neighbors):
            programs = [neighbor] * 2
            programs[i] = "PULL\nOUT 5 RIGHT\nIN 0 LEFT\nPUSH\nJMP 0"
            await b.setup(
                programs,
                owner=i,
                div=(384, 256) if i == 0 else (256, 384),
                prefill=[(i, 0xA5)],
            )
            wave = []
            for n in range(1, 129):
                got = await b.edge(
                    f"isolation{i}-{j}",
                    n,
                    offer=(i, 0x4300 + n // 11) if n % 11 == 0 else None,
                    poll=i if n % 13 == 0 else None,
                )
                state = tuple(got[("even_" if i == 0 else "odd_") + k] for k in WIDTH)
                events = tuple(
                    (got[k] >> i) & 1
                    for k in EVENTS + ["offered", "polled", "pulled", "pushed"]
                )
                wave.append((state, events, got["queues" + str(i)], got["tx"]))
            if j == 0:
                reference = wave
                assert {item[-1] for item in wave} == {0, 1}
            else:
                assert wave == reference
            other = b.c.lanes[LO + 1 - i]
            if j in (1, 2, 3):
                assert other.blocked
            if j == 3:
                assert len(other.rx) == 4
            if j in (4, 5):
                assert other.done if j == 4 else other.fault


async def stress(b):
    rng = Random(512)
    b.cover = [Counter(), Counter()]
    for epoch in range(40):
        owner = epoch % 2
        programs = []
        for i in range(2):
            out = "OUT 5 RIGHT" if i == owner else "DROP"
            programs.append(
                rng.choice(
                    [
                        "PULL\n" + out + "\nJMP 0",
                        "IN 0 RIGHT\nPUSH\nJMP 0",
                        "WAIT 0 1\nIN 0 LEFT\nPUSH\nJMP 0",
                        "SETX 3\nSETY 2\nDJX 2\nDJY 3\nJP 0 1\nJMP 0",
                        "PULL\n" + out + " [1]\nIN 0 LEFT\nPUSH\nJMP 0",
                        "PUSH\nJMP 0",
                        "PULL\nJMP 0",
                    ]
                )
            )
        div = tuple(rng.choice([256, 256, 257, 334, 384, 511, 512]) for _ in range(2))
        limits = tuple(rng.choice([0, 1, 2, 3, 6]) for _ in range(2))
        await b.setup(programs, div=div, limits=limits, owner=owner)
        for n in range(1, 257):
            offer = (
                (rng.randrange(2), rng.randrange(65536))
                if rng.random() < 0.24
                else None
            )
            poll = rng.randrange(2) if rng.random() < 0.24 else None
            await b.edge(
                f"seed512-{epoch}", n, rng.getrandbits(1), offer=offer, poll=poll
            )
    for counts in b.cover:
        print(counts)
        assert counts["edges"] == 10240 and counts["attempt"] > 1000
        assert (
            counts["attempt"]
            == counts["commit"] + counts["fault_evt"] + counts["block_evt"]
        )
        for key in (
            "tx_boundary",
            "rx_boundary",
            "timeout_evt",
            "pin_write",
            "retry_commits",
            "offered_wrap",
            "polled_wrap",
            "pushed_wrap",
            "pulled_wrap",
            "delay_holds",
            "divider_holds",
        ):
            assert counts[key] > 0, key
    (OUT / "coverage.json").write_text(
        json.dumps(b.cover, indent=2, sort_keys=True) + "\n"
    )


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def pair(dut):
    assert __debug__
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start(start_high=False))
    bench = Bench(dut)
    await golden(bench)
    await collisions(bench)
    await directed(bench)
    await isolation(bench)
    await stress(bench)
    print(f"PASS pair bank={BANK} masks=4 isolation=1536 stress=10240 seed=512")
