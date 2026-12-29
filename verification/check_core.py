"""Four-lane comparison at the decoded command, SRAM and physical pin boundary."""

import csv
import json
import os
from collections import Counter
from pathlib import Path
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

from pe512.asm import assemble
from pe512.chip import Chip
from pe512.spec import Cmd, base, frame, xfer
from tests.test_core import command, load

OUT = Path(os.environ["CORE_OUT"])
VECTORS = OUT.parent / "vectors"
STATE = {
    "pc": 7,
    "osr": 16,
    "isr": 16,
    "age": 16,
    "blocked": 1,
    "done": 1,
    "fault": 1,
    "enabled": 1,
    "frac": 8,
    "count": 8,
    "delay": 4,
    "x": 8,
    "y": 8,
}
PULSES = (
    "slot",
    "tick",
    "attempt",
    "commit",
    "pin_write",
    "fault_evt",
    "timeout_evt",
    "stop_evt",
    "done_evt",
    "block_evt",
    "pull_req",
    "push_req",
)
HOST = (
    "offered",
    "polled",
    "pulled",
    "pushed",
    "tx_next",
    "rx_next",
    "tx_credit",
    "rx_data",
)
LANES = range(4)


def read(d, key):
    v = getattr(d, key).value
    assert v.is_resolvable, f"{key} unknown {v}"
    return int(v)


def pack(values, width):
    return sum(v << (i * width) for i, v in enumerate(values))


def part(v, i, width):
    return v >> (i * width) & ((1 << width) - 1)


def pins(owners):
    return sum((i + 1) << (3 * (p - 5)) for p, i in owners.items())


def tag_addr(tag):
    return ((tag[0] & 1) << 7) | tag[1] if tag else 0


def resolve(out, oe, levels, external_low=0):
    assert not (external_low & oe & out), "push-pull contention"
    return (levels & ~external_low & ~oe) | (out & oe)


def samples(s):
    return ((s >> 3) & 31) | ((s >> 8) << 10)


def vectors():
    with (VECTORS / "stim.txt").open() as stim:

        def line():
            return [int(x, 16) for x in next(stim).split()]

        for case in range(44):
            n, mask, owners, od, idle, div, jp, limits, tx, data = line()
            assert n == case
            programs = list(zip(*(line() for _ in range(128)), strict=True))
            cfg = {
                "mask": mask,
                "owners": owners,
                "od": od,
                "idle": idle,
                "div": div,
                "jp": jp,
                "wait_max": limits,
            }
            preload = [(i, part(data, i, 16)) for i in LANES if tx >> i & 1]
            yield programs, cfg, preload, [line() for _ in range(24)]
        assert not stim.read()


class Bench:
    def __init__(self, d):
        self.d = d
        self.r = d.core
        self.pairs = [self.r.banks[i].pair for i in range(2)]
        self.seed = 512
        self.trace = []
        self.sample_failure = None

    async def drive(self, **values):
        await FallingEdge(self.d.clk)
        for k, v in values.items():
            getattr(self.d, k).value = v
        await Timer(1, unit="ns")

    async def rise(self):
        await RisingEdge(self.d.clk)
        await ReadOnly()

    async def setup(
        self, programs, cfg=None, preload=(), reverse=False, readback=False
    ):
        self.cfg = {
            "mask": 15,
            "owners": 0,
            "idle": 0,
            "od": 0,
            "div": pack([256] * 4, 16),
            "jp": 0,
            "wait_max": 0,
        }
        self.cfg.update(cfg or {})
        self.preload = preload
        self.c = c = Chip(reverse=reverse, debug=True)
        d = self.d
        self.images = [assemble(s).image if isinstance(s, str) else s for s in programs]
        assert len(self.images) == 4 and all(len(image) == 128 for image in self.images)
        for i, image in enumerate(self.images):
            load(c, i, image)
            for j, (key, width) in enumerate(
                (("div", 16), ("jp", 5), ("wait_max", 16))
            ):
                assert (
                    command(c, Cmd.WCFG, base(i) + j, part(self.cfg[key], i, width))
                    == 0
                )
        own = self.cfg["owners"]
        for k, v in enumerate(
            [
                self.cfg["od"],
                self.cfg["idle"],
                own & 32767,
                (own >> 15) & 32767,
                own >> 30,
            ],
            2,
        ):
            assert command(c, Cmd.WCFG, k, v) == 0
        await self.drive(
            rst_n=0,
            ena=1,
            ui_in=4,
            uio_in=0,
            run=0,
            halt=0,
            idle_write=0,
            idle_data=0,
            host_req=0,
            host_bank=0,
            host_write=0,
            host_addr=0,
            host_wdata=0,
            offer=0,
            poll=0,
            tx_lane=0,
            rx_lane=0,
            tx_data=0,
            flush=0,
            **self.cfg,
        )
        await self.rise()
        assert not any(
            read(d, k)
            for k in (
                "running",
                "uo_out",
                "uio_oe",
                "uio_out",
                "error",
                "tx_count",
                "rx_count",
            )
        )
        assert not read(self.r, "samples")
        await self.drive(rst_n=1, idle_write=1, idle_data=c.fixed)
        await self.rise()
        assert read(d, "uo_out") == c.fixed << 3
        # Program one bank at a time. Alternate bank and physical address on
        # reads so a response selected with the current request cannot pass.
        for i, image in enumerate(self.images):
            bank = i >> 1
            for pc, w in enumerate(image):
                address = 128 * (i & 1) + pc
                await self.drive(
                    idle_write=0,
                    host_req=1,
                    host_write=1,
                    host_bank=bank,
                    host_addr=address,
                    host_wdata=w,
                )
                assert read(d, "mem_we") == read(d, "mem_en") == 1 << bank
                assert (
                    part(read(d, "mem_addr"), bank, 8) == address
                    and part(read(d, "mem_wdata"), bank, 16) == w
                )
                assert read(d, "host_valid") == read(d, "slot") == 0
                await self.rise()
        if readback:
            last = None
            for j in range(513):
                bank = j & 1
                address = ((j // 2) + bank * 97) % 256
                await self.drive(
                    host_req=int(j < 512),
                    host_write=0,
                    host_bank=bank,
                    host_addr=address,
                )
                assert (
                    read(d, "mem_en") == ((1 << bank) if j < 512 else 0)
                    and read(d, "mem_we") == 0
                )
                if j < 512:
                    assert part(read(d, "mem_addr"), bank, 8) == address
                assert read(d, "host_valid") == int(last is not None)
                if last:
                    assert (
                        tuple(
                            read(d, k) for k in ("reply_bank", "host_tag", "host_word")
                        )
                        == last
                    )
                last = (bank, address, c.banks[bank].words[address])
                await self.rise()
        for i, w in preload:
            await self.drive(host_req=0, host_write=0, offer=1, tx_lane=i, tx_data=w)
            assert read(d, "offered") == 1 << i and command(c, Cmd.TX, i, w) == 0
            await self.rise()
        await self.start()

    async def start(self):
        mask = self.cfg["mask"]
        self.c.active, self.c.history, self.c.length = True, 0, 32
        self.c.shift = frame(Cmd.RUN, data=mask)
        self.c.step()
        assert self.c.host_commit == self.c.shift and self.c.reply >> 28 == 0
        await self.drive(
            idle=self.cfg["idle"],
            run=1,
            halt=0,
            host_req=0,
            host_write=0,
            offer=0,
            poll=0,
            flush=0,
            idle_write=0,
            ui_in=4,
            uio_in=0,
        )
        assert not any(read(self.d, k) for k in (*PULSES, "mem_en", "host_valid"))
        await self.rise()
        assert read(self.d, "running") == 3 and read(self.d, "enabled") == mask
        assert (
            read(self.d, "uo_out") == self.c.fixed << 3
            and read(self.d, "error") == self.c.error
        )
        assert read(self.r, "unused_prime") == 0

    def state(self):
        d, r = self.d, self.r
        result = {
            "fixed": read(d, "uo_out") >> 3,
            "uio_out": read(d, "uio_out"),
            "uio_oe": read(d, "uio_oe"),
            "error": read(d, "error"),
            "running": read(d, "running"),
            "prime": read(r, "unused_prime"),
        }
        for k, width in STATE.items():
            value = (
                read(d, k)
                if k in ("pc", "enabled", "age", "blocked", "done", "fault")
                else read(r, "unused_" + k)
            )
            for i in LANES:
                result[k + str(i)] = part(value, i, width)
        for q in ("tx", "rx"):
            result[q + "_count"] = read(d, q + "_count")
        return result

    def queues(self):
        queues = []
        for i in LANES:
            lane = self.pairs[i >> 1].lanes[i & 1]
            for name in ("tx", "rx"):
                fifo = getattr(lane, name)
                head, n = read(fifo, "read_ptr"), read(fifo, "count")
                assert (head + n) % 4 == read(fifo, "write_ptr")
                queues.append([int(fifo.words[(head + j) % 4].value) for j in range(n)])
        return queues

    def compare(self, label, n, exp, got):
        for k, v in exp.items():
            if got.get(k) != v:
                msg = f"{label} E{n} {k} expected={v} observed={got.get(k)}"
                failure = {
                    "message": msg,
                    "seed": self.seed,
                    "reverse": self.c.order[0],
                    "sampler_failure": self.sample_failure,
                    "config": self.cfg,
                    "prefill": self.preload,
                    "images": self.images,
                    "expected": exp,
                    "observed": got,
                }
                (OUT / "first.json").write_text(json.dumps(failure, indent=2))
                raise AssertionError(msg)

    async def edge(
        self,
        label,
        n,
        ui=4,
        pad=0,
        halt=0,
        *,
        offer=None,
        poll=None,
        cancel=None,
        idle=None,
        flush=0,
        phase=0,
        reference=None,
    ):
        c, d, r = self.c, self.d, self.r
        t, w = offer or (0, 0)
        rx = poll or 0
        reset = cancel in ("rst_n", "ena")
        assert (
            sum(
                [
                    bool(halt),
                    idle is not None,
                    bool(flush),
                    offer is not None or poll is not None,
                ]
            )
            <= 1
        )
        assert not ((pad ^ read(d, "uio_out")) & read(d, "uio_oe")), "pad contention"
        await self.drive(
            idle=self.cfg["idle"],
            run=0,
            halt=halt,
            ena=int(cancel != "ena"),
            rst_n=int(cancel != "rst_n"),
            offer=int(offer is not None),
            tx_lane=t,
            tx_data=w,
            poll=int(poll is not None),
            rx_lane=rx,
            idle_write=int(idle is not None),
            idle_data=idle or 0,
            flush=flush,
        )
        if phase:
            await Timer(7333 - phase, unit="ps")
        d.ui_in.value = ui
        d.uio_in.value = pad
        await Timer(100, unit="ps")
        got = {
            k: read(d, k)
            for k in (
                *PULSES,
                *HOST,
                "error_events",
                "host_valid",
                "mem_en",
                "mem_we",
                "halt",
                "ui_in",
                "uio_in",
            )
        }
        got["host"] = [offer, poll, flush, cancel, idle]
        got["sample"] = read(r, "samples")
        got["tags"] = []
        got["writes"] = []
        got["addresses"] = []
        for bank, p in enumerate(self.pairs):
            got["addresses"].append(read(p, "mem_addr") if read(p, "mem_en") else None)
            got["tags"].append(
                [read(p, k) for k in ("slot_lane", "slot_pc", "slot_word")]
                if read(p, "slot_valid")
                else None
            )
            if read(p, "pin_write"):
                got["writes"].append(
                    [read(p, k) for k in ("pin_owner", "pin_id", "pin_mode")]
                )
        got["successor"] = read(d, "successor_pc")
        active = c.running and not (halt or reset)
        tags = [list(b.returned) if active and b.returned else None for b in c.banks]
        addresses = [tag_addr(b.prime) if active else None for b in c.banks]
        old = [(l.osr, l.isr, list(l.tx), list(l.rx)) for l in c.lanes]
        for i, (_, _, txq, rxq) in enumerate(old):
            for q, words in (("tx", txq), ("rx", rxq)):
                if words:
                    head = getattr(d, q + "_head").value[16 * i + 15 : 16 * i]
                    assert head.is_resolvable and int(head) == words[0]
        old_sample = samples(c.s2)
        cmd = None
        if halt:
            cmd = frame(Cmd.HALT)
        elif idle is not None:
            cmd = frame(Cmd.WCFG, address=3, data=idle)
        elif flush:
            cmd = frame(Cmd.FLUSH, data=flush)
        elif offer is not None or poll is not None:
            cmd = xfer(0, t, rx, w if offer else None, poll is not None)
        if cmd is not None:
            c.active, c.history, c.length, c.shift = True, 0, 32, cmd
        c.step(ui, pad, rst_n=cancel != "rst_n", ena=cancel != "ena")
        if cmd is not None and not reset:
            assert c.host_commit == cmd and c.reply >> 28 == 0

        await self.rise()
        got.update(self.state())
        got["queues"] = self.queues()
        exp = {k: getattr(c, k) for k in PULSES[:4]}
        actions = {k: 0 for k in PULSES[4:]}
        writes = []
        for event, i, *details in c.events:
            bit = 1 << i
            if event == "attempt":
                word = details[1]
                if word & 0xF0FF == 0xB000:
                    actions["pull_req"] |= bit
                if word & 0xF0FF == 0xC000:
                    actions["push_req"] |= bit
                if c.lanes[i].blocked:
                    actions["block_evt"] |= bit
            if event in ("fault", "timeout"):
                actions["fault_evt"] |= bit
                if event == "timeout":
                    actions["timeout_evt"] |= bit
            if event == "commit":
                word = details[1]
                if c.lanes[i].done:
                    actions["done_evt"] |= bit
                if word >> 12 in (8, 9):
                    actions["pin_write"] |= bit
                    mode = (
                        (word >> 5) & 3
                        if word >> 12 == 8
                        else (old[i][0] >> (15 if word & 32 else 0)) & 1
                    )
                    writes.append([i, word & 31, mode])
        actions["stop_evt"] = actions["done_evt"] | actions["fault_evt"]
        exp.update(actions)
        exp.update(fixed=c.fixed, uio_out=c.out, uio_oe=c.oe, error=c.error)
        for k in STATE:
            for i, lane in enumerate(c.lanes):
                exp[k + str(i)] = int(getattr(lane, k))
        for q in ("tx", "rx"):
            count = pack([len(getattr(l, q)) for l in c.lanes], 3)
            exp[q + "_count"] = exp[q + "_next"] = count
        exp.update(
            offered=(int(offer is not None and len(old[t][2]) < 4) << t)
            if not reset
            else 0,
            polled=(int(poll is not None and bool(old[rx][3])) << rx)
            if not reset
            else 0,
            pulled=c.commit & exp["pull_req"],
            pushed=c.commit & exp["push_req"],
            rx_data=old[rx][3][0]
            if poll is not None and old[rx][3] and not reset
            else 0,
            tx_credit=4 - len(c.lanes[t].tx),
            writes=sorted(writes),
            tags=tags,
            addresses=addresses,
            mem_en=3 * int(active),
            mem_we=0,
            host_valid=0,
            error_events=(actions["fault_evt"] << 6) | (actions["timeout_evt"] << 10),
            prime=pack([tag_addr(b.prime) for b in c.banks], 8),
            successor=pack([c.lanes[tag[0]].pc if tag else 0 for tag in tags], 7),
            running=3 * int(c.running),
            queues=[list(q) for l in c.lanes for q in (l.tx, l.rx)],
        )
        if reference:
            got.update(case=int(label[4:]), edge=n)
            self.compare(label, n, reference, got)
        self.compare(label, n, exp, got)
        # Preserve the first sampler discrepancy, but let the externally
        # observable failure identify its functional consequence first.
        stages = (got["sample"], read(r.sampler, "stage1"), read(r.sampler, "stage2"))
        expected_stages = (old_sample, (c.s1 >> 3) & 8191, (c.s2 >> 3) & 8191)
        if stages != expected_stages and self.sample_failure is None:
            self.sample_failure = (label, n, expected_stages, stages)
        if not reference:
            assert self.sample_failure is None, self.sample_failure
        assert not (got["uio_out"] & self.cfg["od"])
        if idle is not None:
            self.cfg["idle"] = idle
        return got


async def golden(b):
    rows = list(csv.DictReader((VECTORS / "expected.csv").read_text().splitlines()))
    assert len(rows) == 1056 and len(rows[0]) == 44
    with (OUT / "observed.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        for case, (programs, cfg, preload, stim) in enumerate(vectors()):
            await b.setup(programs, cfg, preload, reverse=bool(case % 2), readback=True)
            for n, (ui, pad, halt) in enumerate(stim, 1):
                row = {k: int(v) for k, v in rows[case * 24 + n - 1].items()}
                got = await b.edge(f"case{case}", n, ui, pad, halt, reference=row)
                writer.writerow({k: got[k] for k in row})
                if (
                    case in (4, 14, 15, 16, 17, 18, 19, 27, 28, 29, 30, 35, 42, 43)
                    and n <= 10
                ):
                    b.trace.append(got)
    assert b.sample_failure is None, b.sample_failure
    print("PASS 44 cases 1056 rows 44 columns")


async def collisions(b):
    # Each producer fills RX at the same time as the other bank delays its
    # first PULL. On attempt five, offer and poll cross the bank boundary.
    for t in LANES:
        r = t ^ 2
        programs = ["JMP 0"] * 4
        programs[r] = "IN 0 RIGHT\nPUSH\nJMP 0"
        # IN/PUSH/JMP yields pushes on 4,10,16,22,28 (plus parity).
        programs[t] = "NOP [12]\nPULL\nJMP 1"
        await b.setup(programs)
        transfer = 28 + t % 2
        for n in range(1, transfer + 14):
            got = await b.edge(
                f"cross{t}",
                n,
                ui=12 if n % 7 != 0 else 4,
                offer=(t, 0xA555) if n == transfer else None,
                poll=r if n == transfer or transfer + 4 <= n < transfer + 8 else None,
            )
            if n == transfer:
                assert got["block_evt"] == (1 << t) | (1 << r)
                assert got["offered"] == 1 << t and got["polled"] == 1 << r
                assert not got["pulled"] and not got["pushed"]
                assert got["isr" + str(r)] == 0x8000
            if n == transfer + 2:
                assert got["pulled"] == 1 << t and got["pushed"] == 1 << r
                assert got["osr" + str(t)] == 0xA555 and got["isr" + str(r)] == 0
            if n in (transfer, transfer + 2):
                b.trace.append({"cross": t, "edge": n, **got})
    print("PASS 4 cross-bank dual boundary collisions and retries")


async def controls(b):
    cfg = {"idle": 16, "od": 1, "owners": pins({5: 0, 10: 2, 6: 1})}
    programs = [
        "PIN 5 HIGH\nPIN 5 LOW\nDONE",
        "PULL\nPIN 6 HIGH\nDONE",
        "PIN 10 LOW\nPUSH\nFAULT",
        "WAIT 0 1\nDONE",
    ]
    for action in ("halt", "ena", "rst_n"):
        for e in (1, 2, 3, 4, 5, 6):
            await b.setup(programs, cfg, [(1, 0x8111), (3, 45)])
            for n in range(1, e):
                await b.edge(action, n)
            got = await b.edge(action, e, halt=int(action == "halt"), cancel=action)
            assert got["fixed"] == (16 if action == "halt" else 0)
            assert got["uio_oe"] == got["uio_out"] == got["running"] == 0
            assert not any(got[k] for k in (*PULSES, "mem_en", "error_events"))
            if action == "halt":
                await b.start()
                await b.edge("restart", 1)
                fresh = await b.edge("restart", 2)
                assert fresh["slot"] == 5 and fresh["fixed"] == 17
            else:
                assert got["tx_count"] == got["rx_count"] == 0
                await b.edge("no-ghost", 1)
        if action != "halt":
            # Reset invalidates image prefixes. Reload through the real host port.
            await b.setup(programs, cfg)
            for n in range(1, 4):
                await b.edge("reload", n)
    await b.setup(["FAULT", "JMP 0", "PUSH\nJMP 0", "JMP 0"], cfg, [(0, 123), (2, 456)])
    for n in range(1, 5):
        await b.edge("preserve", n, halt=int(n == 4))
    for n, v in enumerate([31, 0, 9], 1):
        got = await b.edge("idle", n, ui=0xFC, pad=255, idle=v)
        assert got["fixed"] == v and got["error"] == 64
    # Write different valid owners while halted, then flush only lane 2.
    for address, value in ((4, 2), (5, 4)):
        assert command(b.c, Cmd.WCFG, address, value) == 0
        b.cfg["owners"] = pack([b.c.cfg[a] for a in (4, 5, 6)], 15)
        await b.drive(idle_write=0, owners=b.cfg["owners"], idle=9)
        b.c.step(0xFC, 255)
        await b.rise()
        assert read(b.d, "uo_out") == b.c.fixed << 3 == 9 << 3
    got = await b.edge("flush", 1, flush=4)
    assert got["tx_count"] == 1 and not got["rx_count"]
    await b.start()
    got = await b.edge("warm", 1)
    assert got["error"] == 64 and got["fixed"] == 9 and got["tx_count"] == 1
    print(
        "PASS 18 cancellations, reset reload, IDLE writes, ownership, sticky restart and flush"
    )


async def cancel_read(b):
    # Exercise the host return mux with an outstanding reply at cancellation.
    for bank in range(2):
        for action in ("halt", "rst_n", "ena"):
            await b.drive(rst_n=0, host_req=0, run=0, halt=0, ena=1)
            await b.rise()
            await b.drive(
                rst_n=1, host_req=1, host_bank=bank, host_write=0, host_addr=128
            )
            await b.rise()
            assert read(b.d, "host_valid") == 1 and read(b.d, "reply_bank") == bank
            await b.drive(
                host_req=0,
                halt=int(action == "halt"),
                ena=int(action != "ena"),
                rst_n=int(action != "rst_n"),
            )
            assert not read(b.d, "host_valid")
            await b.rise()
            await b.drive(halt=0, ena=1, rst_n=1)
            assert not any(read(b.d, k) for k in ("host_valid", "mem_en", "slot"))
            await b.rise()
    print("PASS 6 pending host read cancellations")


async def timing(b):
    # Two real transmitters jump at E8 while either, both or neither
    # receiver reaches its deadline. No wire from TX feeds these inputs.
    cfg = {"owners": pins({5: 0, 7: 2}), "wait_max": pack([0, 3, 0, 3], 16)}
    programs = [
        "PIN 5 HIGH [1]\nPIN 5 LOW\nJMP 0",
        "WAIT 0 1\nDONE",
        "PIN 7 HIGH [1]\nPIN 7 LOW\nJMP 0",
        "WAIT 11 1\nDONE",
    ]
    for winners in range(4):
        await b.setup(programs, cfg)
        transitions = []
        for n in range(1, 20):
            ui = 12 if winners & 1 and n >= 5 else 4
            pad = 2 if winners & 2 and n >= 5 else 0
            got = await b.edge(f"jump{winners}", n, ui, pad)
            if n in range(5, 11):
                b.trace.append({"jump": winners, "edge": n, **got})
            if n == 7:
                assert got["error"] == (
                    (0 if winners & 1 else 0x880) | (0 if winners & 2 else 0x2200)
                )
                assert got["addresses"] == [2, 2]
            if n == 8:
                assert got["commit"] == 5 and got["prime"] == got["successor"] == 0
                assert got["addresses"] == [128 + (winners & 1), 128 + (winners >> 1)]
            if n == 9:
                assert got["addresses"] == [0, 0]
            if n == 10:
                assert got["pin_write"] == 5 and got["fixed"] == 5
            assert got["fixed"] in (0, 5)
            if got["fixed"] != (5 if len(transitions) % 2 else 0):
                transitions.append(n)
        assert transitions == [2, 6, 10, 14, 18]
    for offset in (-6000, -1000, -250, 250, 1000, 6000):
        await b.setup(programs, cfg)
        for n in range(1, 10):
            high = n >= 6 or (n == 5 and offset < 0)
            got = await b.edge(
                f"phase{offset}",
                n,
                12 if high else 4,
                2 if high else 0,
                phase=-offset if n == 5 and offset < 0 else 0,
            )
            if n == 5 and offset > 0:
                await Timer(offset, unit="ps")
                b.d.ui_in.value = 12
                b.d.uio_in.value = 2
            if n == 7:
                assert got["error"] == (0 if offset < 0 else 0x2A80)
                b.trace.append({"offset_ps": offset, "edge": n, **got})
    print("PASS 4 dual jumps, 6 sampling offsets")


async def stretch(b):
    for i in LANES:
        p = 10 + i
        bit = 1 << i
        programs = ["JMP 0"] * 4
        programs[i] = f"PIN {p} LOW\nPIN {p} HIGH\nWAIT {p} 1\nDONE"
        for hold, rise in ((0, 0), (1, 1), (3, 1), (4, 2), (20, 0)):
            await b.setup(
                programs, {"owners": pins({p: i}), "od": bit, "wait_max": 3 << (16 * i)}
            )
            release = 4 + (i & 1)
            for n in range(1, 17):
                low = bit if n <= release + hold else 0
                levels = bit if n > release + hold + rise else 0
                pad = resolve(read(b.d, "uio_out"), read(b.d, "uio_oe"), levels, low)
                got = await b.edge(f"stretch{i}-{hold}-{rise}", n, pad=pad)
                if n == release:
                    assert got["uio_out"] == got["uio_oe"] == 0
            # Last decision at release+6 sees sample from release+4.
            assert got["fault" + str(i)] == int(hold + rise >= 4)
            assert got["done" + str(i)] == int(hold + rise < 4)
    print("PASS 20 open-drain release, stretch and timeout cases")


async def isolation(b):
    # No shared electrical feedback or global actions during the comparison.
    owners = pins({5 + i: i for i in LANES})
    for changed in LANES:
        for variant in ("useful", "WAIT 0 1", "PULL", "PUSH\nJMP 0", "DONE", "FAULT"):
            programs = [
                f"PIN {5 + i} HIGH\nIN 1 LEFT\nPUSH\nPULL\nOUT {5 + i} RIGHT\nJMP 0"
                for i in LANES
            ]
            programs[changed] = (
                "SETX 4\nDJX 1\nJMP 0" if variant == "useful" else variant
            )
            await b.setup(programs, {"owners": owners})
            peers = [i for i in LANES if i != changed]
            wave = []
            for n in range(1, 97):
                peer = peers[n % 3]
                got = await b.edge(
                    "isolate", n, ui=4 | ((n & 1) << 4), offer=(peer, n), poll=peer
                )
                wave.append(
                    [
                        (
                            tuple(got[k + str(i)] for k in STATE),
                            tuple(
                                (got[k] >> i) & 1
                                for k in (
                                    *PULSES,
                                    "offered",
                                    "polled",
                                    "pulled",
                                    "pushed",
                                    "fixed",
                                )
                            ),
                            got["queues"][2 * i : 2 * i + 2],
                        )
                        for i in peers
                    ]
                )
            if variant == "useful":
                reference = wave
            else:
                assert wave == reference
    print("PASS isolation 4 orientations x 6 workloads x 96 edges")


async def stress(b):
    all_counts = {}
    for seed in (512, 2601):
        b.seed = seed
        rng = Random(seed)
        counts = Counter()
        for epoch in range(10):
            programs = []
            owner = {}
            for i in LANES:
                role = (i + epoch) % 4
                fixed = 5 + i
                wire = 10 + i
                owner[fixed] = owner[wire] = i
                loop = f"PIN {fixed} HIGH\nPIN {fixed} LOW\nJMP 0"
                queue = f"PULL\nOUT {fixed} RIGHT\nIN 4 LEFT\nPUSH\nJMP 0"
                drain = f"PIN {wire} LOW\nPIN {wire} HIGH\nWAIT {wire} 1\nIN {wire} LEFT\nPUSH\nJMP 0"
                other = f"IN 1 RIGHT\nPUSH\nJP 0 1\nPIN {fixed} HIGH [1]\nJMP 0"
                if epoch in (2, 6):
                    other = f"PULL\nOUT {5 + (i ^ 2)} LEFT"
                programs.append([loop, queue, drain, other][role])
            div = [256, 257, 384, 511]
            rng.shuffle(div)
            cfg = {
                "owners": pins(owner),
                "od": 15,
                "idle": rng.randrange(32),
                "div": pack(div, 16),
                "wait_max": pack([1 + ((epoch + i) % 4) for i in LANES], 16),
                "jp": pack([rng.choice([0, 1, 4, 14, 16, 17]) for _ in LANES], 5),
            }
            await b.setup(programs, cfg, reverse=bool(epoch % 2))
            transfers = Counter()
            for n in range(1, 1025):
                ui = 4 | (rng.randrange(32) << 3)
                ext = rng.randrange(16) if n % 64 > 8 else 15
                pad = resolve(
                    read(b.d, "uio_out"),
                    read(b.d, "uio_oe"),
                    rng.randrange(256) | 15,
                    ext,
                )
                offer = (
                    (rng.randrange(4), rng.randrange(65536))
                    if rng.randrange(2)
                    else None
                )
                poll = rng.randrange(4) if rng.random() < 0.52 else None
                got = await b.edge(
                    f"seed{seed}-{epoch}",
                    n,
                    ui,
                    pad,
                    offer=offer,
                    poll=poll,
                    phase=rng.randrange(250, 7000),
                )
                counts["edges"] += 1
                counts["reverse_edges"] += int(b.c.order[0] == 1)
                counts["dual_commit"] += int(got["commit"].bit_count() == 2)
                counts["dual_write"] += int(got["pin_write"].bit_count() == 2)
                counts["divergent_pc"] += int(
                    got["pc0"] != got["pc2"] or got["pc1"] != got["pc3"]
                )
                counts["timeouts"] += got["timeout_evt"].bit_count()
                for i, p, mode in got["writes"]:
                    counts[f"writer{i}"] += 1
                    counts["od_release"] += int(
                        p >= 10 and mode != 0 and bool(cfg["od"] >> (p - 10) & 1)
                    )
                for tag in got["tags"]:
                    if (
                        tag
                        and (got["fault_evt"] >> tag[0]) & 1
                        and tag[2] >> 12 in (8, 9)
                    ):
                        counts["denied_write"] += 1
                if offer and poll is not None and (offer[0] ^ poll) & 2:
                    counts["cross_request"] += 1
                    counts["cross_accepted"] += int(
                        bool(got["offered"] and got["polled"])
                    )
                for i in LANES:
                    for k in (
                        "attempt",
                        "commit",
                        "block_evt",
                        "offered",
                        "polled",
                        "pulled",
                        "pushed",
                    ):
                        counts[f"{k}{i}"] += (got[k] >> i) & 1
                        if (
                            k in ("offered", "polled", "pulled", "pushed")
                            and got[k] >> i & 1
                        ):
                            transfers[i, k] += 1
                            if transfers[i, k] % 4 == 0:
                                lane = b.pairs[i >> 1].lanes[i & 1]
                                fifo = (
                                    lane.tx if k in ("offered", "pulled") else lane.rx
                                )
                                ptr = (
                                    "read_ptr"
                                    if k in ("polled", "pulled")
                                    else "write_ptr"
                                )
                                assert read(fifo, ptr) == 0
                                counts[f"{k}_wrap{i}"] += 1
        print(seed, counts, flush=True)
        assert counts["edges"] == 10240 and counts["reverse_edges"] == 5120
        assert all(
            counts[k] > 0
            for k in (
                "dual_commit",
                "dual_write",
                "timeouts",
                "denied_write",
                "od_release",
                "cross_accepted",
                "divergent_pc",
            )
        )
        for i in LANES:
            assert counts[f"writer{i}"] > 0
            for op in ("offered", "pulled", "polled", "pushed"):
                assert counts[f"{op}{i}"] > 40 and counts[f"{op}_wrap{i}"] > 0
        all_counts[seed] = counts
    return all_counts


@cocotb.test(timeout_time=6, timeout_unit="ms")
async def core(dut):
    assert __debug__
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start(start_high=False))
    b = Bench(dut)
    await golden(b)
    await collisions(b)
    await controls(b)
    await cancel_read(b)
    await timing(b)
    await stretch(b)
    await isolation(b)
    counters = await stress(b)
    (OUT / "coverage.json").write_text(
        json.dumps(counters, indent=2, sort_keys=True) + "\n"
    )
    (OUT / "trace.json").write_text(json.dumps(b.trace) + "\n")
    print("PASS core stress=20480 seeds=512,2601")
