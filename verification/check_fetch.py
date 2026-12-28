"""Pin-level checks for a pair of single-port instruction stores."""

import csv
import json
from collections import Counter
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

from verification.vectors.fetch_rows import BUILD, Row, pairs
from verification.vectors.make_fetch_vectors import images

SEED = 512
BANKS = range(2)


class Port:
    """Independent reference. Keep a PC per window and one outstanding read."""

    def __init__(self, bank):
        self.bank = bank
        self.mem = [None] * 256  # Test-only physical history survives warm reset.
        self.pending = None
        self.pcs = [0, 0]
        self.samples = set()
        self.tags = set()
        self.counts = Counter()

    def address(self, turn):
        return 128 * turn + self.pcs[turn]

    def decide(self, rng, mask):
        if self.pending is None:
            return 0
        _, addr = self.pending
        window, pc = divmod(addr, 128)
        lane = 2 * self.bank + window
        if not mask & (1 << lane):
            self.counts["inactive"] += 1
            return pc
        choice = rng.choice(("hold", "sequential", "branch"))
        self.counts[choice] += 1
        if choice == "hold":
            return pc
        if choice == "sequential":
            return (pc + 1) % 128
        return rng.randrange(128)


class Checker:
    def __init__(self, dut):
        self.dut = dut
        self.ports = [Port(j) for j in BANKS]
        self.mask = 0
        self.turn = 0
        self.cycle = 0
        self.trace = []
        self.history = []
        self.case = "boot"

    def pin(self, bank, name, expected):
        signal = getattr(self.dut, name)
        width = len(signal) // 2
        # Slice before conversion. A different port may legally carry X data.
        bits = str(signal.value)[(1 - bank) * width : (2 - bank) * width]
        actual = int(bits, 2) if set(bits) <= {"0", "1"} else bits
        if actual != expected:
            raise AssertionError(
                f"{self.case} bank={bank} {name} expected={int(expected)} "
                f"observed={actual} cycle={self.cycle} seed={SEED} {self.context}"
            )
        return actual

    async def edge(
        self,
        op="step",
        mask=0,
        successors=(0, 0),
        host=None,
        rows=None,
        stress=False,
        record=False,
    ):
        """Host command is (bank, physical address, data), with None for a read."""
        self.cycle += 1
        dut = self.dut
        kill = op in ("reset", "deselect", "halt")
        start = op == "run" and not self.mask
        fetching = bool(self.mask) and not kill
        target, address, data = host if host else (0, 0, None)
        self.context = (
            f"op={op} mask={self.mask} turn={self.turn} successors={successors} "
            f"host={host} pending={[p.pending for p in self.ports]}"
        )
        await FallingEdge(dut.clk)
        dut.rst_n.value = int(op != "reset")
        dut.ena.value = int(op != "deselect")
        dut.run.value = int(op == "run")
        dut.halt.value = int(op == "halt")
        dut.mask.value = mask
        dut.successor_pc.value = successors[0] | successors[1] << 7
        dut.host_req.value = int(host is not None)
        dut.host_bank.value = target
        dut.host_addr.value = address
        dut.host_write.value = int(data is not None)
        dut.host_wdata.value = data or 0
        await Timer(1, unit="ns")
        await ReadOnly()

        observations = []
        for j, port in enumerate(self.ports):
            self.pin(j, "running", bool(self.mask))
            access = (
                host is not None and target == j and not (kill or start or fetching)
            )
            writing = access and data is not None
            self.pin(j, "mem_en", fetching or access)
            self.pin(j, "mem_we", writing)
            sample = lane = pc = word = -1
            next_read = None
            if fetching:
                sample = self.pin(j, "mem_addr", port.address(self.turn))
                next_read = ("slot", sample)
                if stress:
                    port.samples.add(sample)
                    port.counts["samples"] += 1
            elif access:
                self.pin(j, "mem_addr", address)
                if writing:
                    self.pin(j, "mem_wdata", data)
                else:
                    next_read = ("host", address)

            kind, tag = port.pending or (None, None)
            slot = self.pin(j, "slot_valid", kind == "slot" and not kill)
            response = self.pin(j, "host_valid", kind == "host" and not kill)
            if slot:
                window, old_pc = divmod(tag, 128)
                lane = self.pin(j, "slot_lane", 2 * j + window)
                pc = self.pin(j, "slot_pc", old_pc)
                enabled = bool(self.mask & (1 << lane))
                if port.mem[tag] is not None:
                    word = self.pin(j, "slot_word", port.mem[tag])
                else:
                    assert not enabled, self.context
                    port.counts["untrusted_slots"] += 1
                if not enabled:
                    assert successors[j] == pc, self.context
                port.pcs[window] = successors[j]
                if stress:
                    port.tags.add((lane, pc))
                    port.counts["returns"] += 1
            elif stress and kill and kind == "slot":
                port.counts["cancelled"] += 1
            self.pin(j, "allowed", bool(slot and self.mask & (1 << lane)))
            if response:
                self.pin(j, "host_tag", tag)
                if port.mem[tag] is None:
                    # A completed read does not establish data trust or status 7.
                    port.counts["unwritten"] += 1
                else:
                    self.pin(j, "host_word", port.mem[tag])
                    port.counts["readbacks"] += 1
            if writing:
                port.mem[address] = data
            if kill or start:
                port.pcs = [0, 0]
            port.pending = next_read
            observations.append((sample, lane, pc, word))

        if kill or start:
            self.mask = 0 if kill else mask
            self.turn = 0
        elif fetching:
            self.turn ^= 1
        await RisingEdge(dut.clk)
        await ReadOnly()
        for j, port in enumerate(self.ports):
            active = self.pin(j, "running", bool(self.mask))
            prime = self.pin(j, "prime_addr", port.address(self.turn)) if active else -1
            sample, lane, pc, word = observations[j]
            if rows:
                r = rows[j]
                observed = Row(
                    r.mask,
                    r.edge,
                    op,
                    j,
                    sample,
                    lane,
                    pc,
                    word,
                    successors[j] if lane >= 0 else -1,
                    prime,
                )
                if observed != r:
                    raise AssertionError(
                        f"{self.case} expected={r} observed={observed}"
                    )
                self.trace.append(observed)
            if record:
                self.history.append((self.case, op, j, sample, lane, pc, word, prime))

    async def load(self, banks):
        for addr in range(256):
            for j in BANKS:
                await self.edge(host=(j, addr, banks[j][addr]))

    async def read_all(self):
        for addr in range(256):
            for j in BANKS:
                await self.edge(host=(j, addr, None))
        await self.edge()


async def partial(c):
    # Only L0 is loaded. Still schedule all other windows without trusting data.
    for addr, word in enumerate(images()[0]):
        await c.edge(host=(0, addr, word))
    decisions = [(0, 0), (127, 127), (37, 0), (0, 0), (0, 0)]
    for e, op in enumerate(("run", "step", "step", "step", "halt")):
        c.case = f"partial mask=1 E{e}"
        await c.edge(op, int(e == 0), decisions[e])
    assert [p.counts["untrusted_slots"] for p in c.ports] == [1, 2]


async def replay(c):
    program = images()
    await c.load([program[0] + program[1], program[2] + program[3]])
    for a, b in pairs():
        c.case = f"mask={a.mask} E{a.edge}"
        # Only the lane decisions cross from the model. Poison unused inputs.
        decisions = tuple(
            r.successor_pc if r.successor_pc >= 0 else 127 for r in (a, b)
        )
        await c.edge(a.op, a.mask if a.op == "run" else 0, decisions, rows=(a, b))
    assert len(c.trace) == 600
    with (BUILD / "observed.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(Row._fields)
        writer.writerows(c.trace)
    c.dut._log.info("PASS: 600 reference rows, 300 paired edges, 15 masks")


async def directed(c):
    patterns = [[0xA000 + 256 * j + a for a in range(256)] for j in BANKS]
    c.case = "physical readback"
    await c.load(patterns)
    await c.read_all()
    assert all(p.counts["readbacks"] == 256 for p in c.ports)

    # Challenge the shared port at RUN, during fetch and at HALT, then reread all.
    for j in BANKS:
        c.case = f"conflict bank={j}"
        await c.edge("run", 15, host=(j, 0, 0))
        await c.edge(host=(j, 127, 0))
        await c.edge(successors=(127, 127), host=(j, 128, 0))
        await c.edge(successors=(127, 127), host=(j, 255, None))
        await c.edge(successors=(0, 0))
        await c.edge(successors=(0, 0))
        await c.edge("halt", host=(j, 255, 0))
    await c.read_all()

    # Kill outstanding fetches at both parities, including the startup gap.
    for n in (1, 2, 3, 4):
        c.case = f"restart after {n} samples"
        await c.edge("run", 15, record=True)
        for _ in range(n):
            await c.edge(successors=(37, 127), record=True)
        await c.edge("halt", record=True)
    for op in ("halt", "reset", "deselect"):
        for j in BANKS:
            c.case = f"cancel host {op} bank={j}"
            addr = j * 255
            await c.edge(host=(j, addr, None))
            await c.edge(op, host=(j, addr, 0))
            await c.edge()
            await c.edge(host=(j, addr, None))
            await c.edge()
    for op in ("reset", "deselect"):
        c.case = f"cancel fetch {op}"
        await c.load(patterns)
        await c.edge("run", 15, record=True)
        await c.edge(record=True)
        await c.edge(op, host=(1, 255, 0), record=True)
        await c.edge(record=True)
        await c.read_all()
    await c.load(patterns)
    with (BUILD / "controls.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["case", "op", "bank", "sample", "lane", "pc", "word", "prime"])
        writer.writerows(c.history)
    c.dut._log.info(
        "PASS: 512 distinct locations, collisions, cancellation and restart"
    )


async def stress(c):
    rng = Random(SEED)
    for i in range(10_000):
        c.case = f"stress edge={i}"
        if i % 500 == 0:
            await c.edge("run", rng.randint(1, 15) if i % 1000 else 15, stress=True)
        elif i % 500 == 499:
            await c.edge("halt", stress=True)
        else:
            decisions = tuple(p.decide(rng, c.mask) for p in c.ports)
            await c.edge(successors=decisions, stress=True)
    report = []
    for p in c.ports:
        counts = p.counts
        assert p.pending is None and counts["samples"] == 9960
        assert counts["returns"] == 9940 and counts["cancelled"] == 20
        assert all(counts[k] for k in ("hold", "sequential", "branch", "inactive"))
        assert p.samples == set(range(256))
        assert p.tags == {(2 * p.bank + a // 128, a % 128) for a in range(256)}
        report.append(
            dict(bank=p.bank, addresses=len(p.samples), tags=len(p.tags), **counts)
        )
    result = {
        "seed": SEED,
        "stress_edges": 10000,
        "total_edges": c.cycle,
        "banks": report,
    }
    (BUILD / "coverage.json").write_text(json.dumps(result, indent=2) + "\n")
    c.dut._log.info("coverage %s", result)


@cocotb.test(timeout_time=1, timeout_unit="ms")
async def fetch_pair(dut):
    for name in (
        "rst_n",
        "run",
        "halt",
        "mask",
        "successor_pc",
        "host_req",
        "host_bank",
        "host_write",
        "host_addr",
        "host_wdata",
    ):
        getattr(dut, name).value = 0
    dut.ena.value = 1
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start(start_high=False))
    await RisingEdge(dut.clk)
    await ReadOnly()
    c = Checker(dut)
    for j in BANKS:
        await c.edge(host=(j, j * 255, None))
    await c.edge()
    assert all(p.counts["unwritten"] == 1 for p in c.ports)
    await partial(c)
    await replay(c)
    await directed(c)
    await stress(c)
    dut._log.info("PASS: fetch pair stress=10000 seed=512")
