"""Check the legal TX0/RX2 fixture at the pins, independently of the generator."""

from collections import Counter, deque
from itertools import zip_longest
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

from verification.vectors.prepare import CSV, checked_rows

SEED = 512
GRANTS = ("tx_accepted", "rx_valid", "pull_accepted", "push_accepted")


def words(field):
    return [int(word, 16) for word in field.split()]


def xfer(tag, offer=None, poll=False):
    return (
        0xD0080000
        | (tag << 24)
        | (int(poll) << 22)
        | (0 if offer is None else 0x800000 | offer)
    )


class Queue:
    """Unbounded deque with explicit admission and coverage of modulo-four advances."""

    def __init__(self):
        self.data = deque()
        self.coverage = Counter()
        self.clear()

    def clear(self):
        self.data.clear()
        self.advances = Counter()
        self.blocked = {}

    def update(self, clear, write, read, accept, pop, stress):
        if clear:
            self.clear()
            return
        if stress:
            self.coverage[len(self.data)] += 1
        for op, requested, granted, payload in (
            ("write", write is not None, accept, write),
            ("read", read, pop, None),
        ):
            if granted:
                self.advances[op] += 1
                if stress and self.advances[op] % 4 == 0:
                    self.coverage[op + "_wrap"] += 1
                if stress and op in self.blocked and self.blocked[op] == payload:
                    self.coverage[op + "_retry"] += 1
                self.blocked.pop(op, None)
            elif requested:
                self.blocked[op] = payload
                if stress:
                    self.coverage[op + "_denied"] += 1
        if pop:
            self.data.popleft()
        if accept:
            self.data.append(write)

    def finish(self):
        for k in [
            0,
            1,
            2,
            3,
            4,
            "write_wrap",
            "read_wrap",
            "write_retry",
            "read_retry",
        ]:
            assert self.coverage[k] > 0, (k, self.coverage)
        return dict(self.coverage)


class Checker:
    def __init__(self, dut):
        self.dut = dut
        self.tx, self.rx = Queue(), Queue()
        self.cycle = 0
        self.reply = 0
        self.phase = "init"
        self.osr = self.isr = 0

    def check(self, label, expected, observed):
        if expected != observed:
            raise AssertionError(
                f"{self.context} {label} expected={expected} observed={observed}"
            )

    def pins(self, **expected):
        actual = {}
        for name in expected:
            signal = getattr(self.dut, name).value
            actual[name] = int(signal) if signal.is_resolvable else str(signal)
        self.check("pins", expected, actual)
        return actual

    def state(self):
        for name, queue in (("tx", self.tx), ("rx", self.rx)):
            n = len(queue.data)
            self.pins(
                **{
                    name + "_count": n,
                    name + "_empty": int(n == 0),
                    name + "_full": int(n == 4),
                }
            )
            if n:
                self.pins(**{name + "_head": queue.data[0]})

    async def edge(
        self,
        request=None,
        pull=False,
        push=None,
        *,
        reset=False,
        flush_tx=False,
        flush_rx=False,
        stress=False,
    ):
        dut = self.dut
        self.cycle += 1
        tx, rx = tuple(self.tx.data), tuple(self.rx.data)
        valid = request is not None
        # Leave legal offer and poll bits high on idle to catch missing strobe gating.
        word = request if valid else 0xD0C8CAFE
        assert word & 0xF03F0000 == 0xD0080000
        assert word & 0x800000 or not word & 0xFFFF
        assert not (valid and (flush_tx or flush_rx))
        offer = word & 0xFFFF if valid and word & 0x800000 else None
        poll = bool(valid and word & 0x400000)
        self.context = (
            f"{self.phase} cycle={self.cycle} seed={SEED} "
            f"valid={valid} request={word:08X} pull={pull} push={push} "
            f"reset={reset} flush={flush_tx}/{flush_rx} old={tx}/{rx}"
        )
        clear_tx, clear_rx = reset or flush_tx, reset or flush_rx
        a = not clear_tx and offer is not None and len(tx) < 4
        b = not clear_rx and poll and bool(rx)
        u = not clear_tx and pull and bool(tx)
        v = not clear_rx and push is not None and len(rx) < 4
        grants = tuple(map(int, (a, b, u, v)))
        await FallingEdge(dut.clk)
        dut.rst_n.value = int(not reset)
        dut.flush_tx.value = int(flush_tx)
        dut.flush_rx.value = int(flush_rx)
        dut.xfer_valid.value = int(valid)
        dut.request.value = word
        dut.pull_req.value = int(pull)
        dut.push_req.value = int(push is not None)
        dut.push_data.value = push if push is not None else self.isr
        await Timer(1, unit="ns")
        await ReadOnly()
        self.state()
        observed = self.pins(**dict(zip(GRANTS, grants, strict=True)))
        if reset:
            self.osr = self.isr = 0
        else:
            if push is not None:
                self.isr = push
            if observed["pull_accepted"]:
                self.osr = self.pins(tx_head=tx[0])["tx_head"]
            if observed["push_accepted"]:
                self.isr = 0

        self.tx.update(clear_tx, offer, pull, a, u, stress)
        self.rx.update(clear_rx, push, poll, v, b, stress)
        nt, nr = len(self.tx.data), len(self.rx.data)
        self.pins(tx_next_count=nt, rx_next_count=nr)
        if reset:
            self.reply = 0
        elif valid:
            self.reply = (
                word & 0x0F000000
                | a << 23
                | b << 22
                | (4 - nt) << 19
                | (rx[0] if b else 0)
            )

        await RisingEdge(dut.clk)
        await ReadOnly()
        self.state()
        registered = self.pins(reply_valid=int(valid and not reset), reply=self.reply)
        return tuple(observed.values()), registered["reply"]

    async def drain(self):
        tx, rx = [], []
        for _ in range(max(len(self.tx.data), len(self.rx.data))):
            grants, reply = await self.edge(xfer(0, poll=True), pull=True)
            if grants[2]:
                tx.append(self.osr)
            if grants[1]:
                rx.append(reply & 0xFFFF)
        self.check("empty", (0, 0), (len(self.tx.data), len(self.rx.data)))
        return tx, rx

    async def replay(self, row):
        self.phase = "case=" + row["case"]
        await self.edge(reset=True)
        tx, rx = (words(row[k + "_initial_hex"]) for k in ("tx", "rx"))
        self.check(
            "initial counts",
            (int(row["tx_before"]), int(row["rx_before"])),
            (len(tx), len(rx)),
        )
        for t, r in zip_longest(tx, rx):
            await self.edge(xfer(0, t) if t is not None else None, push=r)

        self.isr = 0x5AC3
        req = int(row["request_hex"], 16)
        self.check(
            "encoding",
            xfer(
                4,
                0xBEEF if int(row["host_offer"]) else None,
                bool(int(row["host_poll"])),
            ),
            req,
        )
        grants, reply = await self.edge(
            req,
            bool(int(row["lane0_pull"])),
            self.isr if int(row["lane2_push"]) else None,
        )
        self.check("grants", tuple(int(row[k]) for k in GRANTS), grants)
        self.pins(tx_count=int(row["tx_after"]), rx_count=int(row["rx_after"]))
        self.check("credit", int(row["tx_free_after"]), reply >> 19 & 7)
        self.check("OSR0", int(row["osr0_after_hex"], 16), self.osr)
        self.check("ISR2", 0 if int(row["push_accepted"]) else 0x5AC3, self.isr)
        self.check("RX word", int(row["rx_return_hex"], 16), reply & 0xFFFF)
        self.check("reply", int(row["expected_reply_hex"], 16), reply)
        if row["case"] in ("304", "400"):
            self.dut._log.info(
                "%s grants=%s final=%d/%d free=%d reply=%08X",
                self.phase,
                grants,
                len(self.tx.data),
                len(self.rx.data),
                reply >> 19 & 7,
                reply,
            )
        self.check(
            "ordered drain",
            (words(row["tx_final_hex"]), words(row["rx_final_hex"])),
            await self.drain(),
        )


async def directed(c):
    c.phase = "directed"
    await c.edge(reset=True)
    await c.edge(xfer(15, 0, True), True, 0)
    await c.edge(xfer(0, 1, True), True, 1)  # old RX data zero is valid
    await c.edge(xfer(1))
    for _ in range(5):
        await c.edge()
    for i in range(12):
        await c.edge(xfer(i, i + 2, True), True, i + 20)
    await c.edge(flush_tx=True, pull=True)
    await c.edge(xfer(2, 42))
    await c.edge(flush_rx=True, push=99)
    await c.edge(pull=True, push=17)
    c.check("retained OSR", 42, c.osr)
    await c.edge(xfer(3, 13), pull=True)
    c.check("denied PULL", 42, c.osr)
    await c.edge(pull=True)
    c.check("retried PULL", 13, c.osr)
    for i in range(4):
        await c.edge(xfer(i, i), push=i if i < 3 else None)
    await c.edge(xfer(4, 0xAAAA, True), True, 0xBBBB)
    c.check("denied PUSH", 0xBBBB, c.isr)
    await c.edge(xfer(5, 0xAAAA), push=c.isr)
    c.check("retried PUSH", 0, c.isr)
    await c.drain()
    await c.edge(xfer(6, 7), push=8)
    await c.edge(xfer(7, 9, True), True, 10, reset=True)
    await c.edge(xfer(8, 11), push=12)
    await c.drain()


async def stress(c):
    rng = Random(SEED)
    c.phase = "stress"
    await c.edge(reset=True)
    # Keep each refused operation pending independently until it succeeds.
    offer = push = None
    poll = pull = False
    for i in range(10_000):
        if offer is None and rng.getrandbits(1):
            offer = rng.randrange(65536)
        if push is None and rng.getrandbits(1):
            push = rng.randrange(65536)
        poll = poll or bool(rng.getrandbits(1))
        pull = pull or bool(rng.getrandbits(1))
        valid = offer is not None or poll or bool(rng.getrandbits(1))
        req = xfer(i % 16, offer, poll) if valid else None
        (a, b, u, v), _ = await c.edge(req, pull, push, stress=True)
        if a:
            offer = None
        if v:
            push = None
        poll = poll and not b
        pull = pull and not u
    await c.drain()
    for name, queue in (("TX", c.tx), ("RX", c.rx)):
        c.dut._log.info("%s coverage %s", name, queue.finish())


@cocotb.test(timeout_time=1, timeout_unit="ms")
async def fifo_xfer(dut):
    rows = checked_rows(CSV)
    dut.rst_n.value = 0
    dut.xfer_valid.value = 0
    dut.flush_tx.value = dut.flush_rx.value = 0
    dut.pull_req.value = dut.push_req.value = 0
    dut.request.value = xfer(0)
    dut.push_data.value = 0
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start(start_high=False))
    # Icarus can report X -> 0 at clock startup as a falling edge.
    # Let synchronous reset establish known state before the first snapshot.
    await RisingEdge(dut.clk)
    await ReadOnly()
    checker = Checker(dut)
    for row in rows:
        await checker.replay(row)
    await directed(checker)
    await stress(checker)
    dut._log.info(
        "PASS: FIFO XFER cases=%d directed=pass stress=10000 seed=%d edges=%d",
        len(rows),
        SEED,
        checker.cycle,
    )
