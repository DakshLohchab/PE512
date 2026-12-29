"""Compare same-edge lane intents and post-edge registers against PE-512."""

import csv
import json
import os
from collections import Counter
from pathlib import Path
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

from pe512.spec import PAD, xfer
from tests.test_core import fixture, simultaneous
from verification.vectors.lane_rows import checked_cases

SEED = 512
OUT = Path(os.environ.get("OUT", "build/pe512_lane"))
STATE = [
    "enabled",
    "pc",
    "x",
    "y",
    "osr",
    "isr",
    "frac",
    "count",
    "delay",
    "age",
    "blocked",
    "done",
    "fault",
]
EDGE = ["slot", "tick", "attempt", "commit", "timeout_evt"]
EVENTS = EDGE + [
    "block_evt",
    "done_evt",
    "fault_evt",
    "stop_evt",
    "pull_req",
    "push_req",
    "pin_write",
]
EXTERNAL = [
    "word",
    "tag_valid",
    "div",
    "direct_bit",
    "jp_bit",
    "owner_ok",
    "tx_available",
    "tx_head",
    "rx_room",
]
ZERO = dict.fromkeys(STATE, 0)


def read(dut, fields):
    result = {}
    for name in fields:
        value = getattr(dut, name).value
        result[name] = int(value) if value.is_resolvable else str(value)
    return result


def stimulus(row):
    action = row["action"]
    values = {k: row[k] for k in EXTERNAL}
    values.update(
        tag_lane=0,
        tag_pc=row["pc_before"],
        wait_max=row["limit"],
        rst_n=int(action != "reset"),
        ena=int(action != "disable"),
        run=int(action == "run"),
        run_enable=1,
        halt=int(action == "halt"),
    )
    return values


def expected_events(row, before):
    result = {k: row[k] for k in EDGE}
    attempted = row["attempt"]
    op = row["word"] >> 12
    fault = attempted and row["fault"]
    done = attempted and row["done"]
    result.update(
        block_evt=int(attempted and row["blocked"]),
        done_evt=done,
        fault_evt=fault,
        stop_evt=done | fault,
        pull_req=int(attempted and op == 11 and row["word"] & 255 == 0),
        push_req=int(attempted and op == 12 and row["word"] & 255 == 0),
        pin_write=int(row["commit"] and op in (8, 9)),
        successor_pc=row["pc"] if row["commit"] else before["pc"],
    )
    if result["push_req"]:
        result["push_data"] = before["isr"]
    if result["pin_write"]:
        result["pin_id"] = row["word"] & 31
        if op == 8:
            result["pin_mode"] = (row["word"] >> 5) & 3
        else:
            result["pin_mode"] = (before["osr"] >> (15 if row["word"] & 32 else 0)) & 1
    return result


class Checker:
    def __init__(self, dut, trace):
        self.dut = dut
        self.trace = trace
        self.before = ZERO.copy()
        self.counts = Counter()
        self.program = []

    async def drive(self, values):
        await FallingEdge(self.dut.clk)
        assert not (values["run"] and values["halt"])
        for name, value in values.items():
            getattr(self.dut, name).value = value
        await Timer(1, unit="ns")
        await ReadOnly()

    async def start(self, program):
        self.program = program
        for run in (0, 1):
            values = dict.fromkeys(EXTERNAL, 0)
            values.update(
                div=256,
                rst_n=run,
                ena=1,
                run=run,
                run_enable=1,
                halt=0,
                tag_lane=0,
                tag_pc=0,
                wait_max=0,
            )
            await self.drive(values)
            assert read(self.dut, EVENTS) == dict.fromkeys(EVENTS, 0)
            await RisingEdge(self.dut.clk)
            await ReadOnly()
            self.before = dict(ZERO, enabled=run)
            assert read(self.dut, STATE) == self.before

    async def check(self, row):
        values = stimulus(row)
        expected = expected_events(row, self.before)
        post = {k: row[k] for k in STATE}
        await self.drive(values)
        pre = read(self.dut, STATE)
        actual = read(self.dut, expected)
        await RisingEdge(self.dut.clk)
        await ReadOnly()
        observed = read(self.dut, STATE)
        checks = [
            (self.before, pre),
            (expected, actual),
            (post, observed),
            ({"pc": row["pc_before"], "isr": row["isr_before"]}, pre),
        ]
        for wanted, got in checks:
            for key, value in wanted.items():
                if value != got[key]:
                    mismatch = {
                        "seed": SEED,
                        "case": row["case"],
                        "edge": row["edge"],
                        "program": self.program,
                        "inputs": values,
                        "expected_pre": self.before,
                        "pre": pre,
                        "expected_events": expected,
                        "events": actual,
                        "expected_post": post,
                        "post": observed,
                    }
                    (OUT / "first_failure.json").write_text(
                        json.dumps(mismatch, indent=2) + "\n"
                    )
                    raise AssertionError(
                        f"{row['case']} E{row['edge']} {key} expected={value} observed={got[key]} "
                        f"seed={SEED} word={row['word']:04X}"
                    )
        assert actual["commit"] <= actual["attempt"] <= actual["tick"] <= actual["slot"]
        assert actual["attempt"] == sum(
            actual[k] for k in ("commit", "block_evt", "fault_evt")
        )
        if actual["slot"]:
            assert values["tag_pc"] == pre["pc"]
        if not actual["attempt"]:
            assert not any(actual[k] for k in EVENTS if k not in ("slot", "tick"))
        counts = self.counts
        counts["edges"] += 1
        for k in EVENTS:
            counts[k] += actual[k]
        counts["retries"] += pre["blocked"] and actual["attempt"]
        counts["divider_holds"] += int(
            actual["slot"]
            and pre["enabled"]
            and not (pre["done"] or pre["fault"] or actual["tick"])
        )
        counts["delay_holds"] += actual["tick"] - actual["attempt"]
        counts["blocked_skips"] += int(
            pre["blocked"] and actual["slot"] and not actual["tick"]
        )
        self.trace.writerow(
            dict(
                case=row["case"],
                edge=row["edge"],
                action=row["action"],
                word=row["word"],
                pc_before=pre["pc"],
                isr_before=pre["isr"],
                **actual,
                **observed,
            )
        )
        self.before = post


def model_rows(name, program, edges, div, limit, rng=None, owner=1, tx=(), rx=()):
    """Advance the unchanged Chip. Supply sampled bits once, before step()."""
    chip = fixture(
        {0: program + [PAD] * (128 - len(program))},
        {16: div, 17: 10, 18: limit, 4: owner},
    )
    chip.lanes[0].tx.extend(tx)
    chip.lanes[0].rx.extend(rx)
    for e in range(1, edges + 1):
        lane = chip.lanes[0]
        tag = chip.banks[0].returned
        valid = bool(tag and tag[0] == 0)
        word = tag[2] if valid else PAD
        if valid:
            assert tag[1] == lane.pc
        action = "step"
        if rng:
            action = rng.choice(["step"] * 6 + ["offer", "poll"])
        s = chip.s2 if action == "step" else 4
        pins = ((s >> 3) & 31) | ((s >> 8) << 10)
        row = {
            "case": name,
            "edge": e,
            "action": action,
            "div": div,
            "limit": limit,
            "tag_valid": int(valid),
            "pc_before": lane.pc,
            "word": word,
            "direct_bit": (pins >> (word & 31)) & 1,
            "jp_bit": (pins >> 10) & 1,
            "owner_ok": int((word & 31) == 5 and owner == 1),
            "tx_available": int(bool(lane.tx)),
            "tx_head": lane.tx[0] if lane.tx else 0,
            "rx_room": int(len(lane.rx) < 4),
            "isr_before": lane.isr,
        }
        if action == "step":
            chip.step(
                ui_in=4 | (rng.getrandbits(5) << 3 if rng else 0),
                uio_in=rng.getrandbits(8) if rng else 0,
            )
        else:
            request = (
                xfer(0, 0, 3, rng.getrandbits(16))
                if action == "offer"
                else xfer(0, 3, 0, 0)
            )
            assert simultaneous(chip, request) >> 28 == 0
        for key in EDGE[:-1]:
            row[key] = getattr(chip, key) & 1
        row["timeout_evt"] = int(any(t[:2] == ("timeout", 0) for t in chip.events))
        row.update({k: int(getattr(lane, k)) for k in STATE})
        yield row


async def play(checker, program, rows):
    await checker.start(program)
    for row in rows:
        await checker.check(row)


async def random_runs(c):
    rng = Random(SEED)
    dividers = set()
    for i in range(160):
        div = rng.randint(256, 65535 if i % 10 == 9 else 0x380)
        dividers.add(div)
        # Short loops, branches and FIFO stalls. End some programs in traps or DONE.
        choices = [
            0xB000,
            0xC000,
            0x5080,
            0xA020,
            0xA000,
            0x9005,
            0x9025,
            0x8025,
            0xD080,
            0x4080,
            0xE000,
            0x2000,
            0x3000,
            0x6001,
            0x7002,
            0,
            0x1000,
        ]
        program = [rng.choice(choices) | (rng.randrange(3) << 8) for _ in range(6)]
        program.append(rng.choice([0x1000, 1, 2, PAD]))
        if i % 4 == 0:
            program[0] = rng.choice([0x5080, 0xB000, 0xC000])
        rows = model_rows(
            f"random-{i}",
            program,
            64,
            div,
            rng.choice([0, 1, 2, 3, 8]),
            rng,
            rng.randrange(2),
            [rng.getrandbits(16) for _ in range(rng.randrange(3))],
            list(range(rng.randrange(5))),
        )
        await play(c, program, rows)
    assert c.counts["edges"] == 10240 and len(dividers) > 100
    for k in (
        "attempt",
        "retries",
        "fault_evt",
        "commit",
        "divider_holds",
        "delay_holds",
        "blocked_skips",
        "pin_write",
        "pull_req",
        "push_req",
        "timeout_evt",
        "done_evt",
    ):
        assert c.counts[k] > 0, (k, c.counts)
    return len(dividers)


@cocotb.test(timeout_time=1, timeout_unit="ms")
async def lane(dut):
    cases = checked_cases()
    dut.rst_n.value = 0
    dut.ena.value = 1
    dut.run.value = dut.halt.value = 0
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start(start_high=False))
    await RisingEdge(dut.clk)
    results = {}
    fields = [
        "case",
        "edge",
        "action",
        "word",
        "pc_before",
        "isr_before",
        *EVENTS,
        "successor_pc",
        "push_data",
        "pin_id",
        "pin_mode",
        *STATE,
    ]
    with (OUT / "observed.csv").open("w", newline="") as f:
        trace = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        trace.writeheader()
        c = Checker(dut, trace)
        for name, rows in cases.items():
            program = {r["pc_before"]: r["word"] for r in rows if r["tag_valid"]}
            await play(c, program, rows)
            if name == "delay":
                dut._log.info("PASS: fraction carry delay")
        assert c.counts["edges"] == 1328
        results["reference"] = dict(c.counts)
        dut._log.info("PASS: 20 cases 1328 lane edges")
        c.counts.clear()
        for div in (0x101, 0x1FF, 0xFF00):
            loop = [0x1000]
            await play(c, loop, model_rows(f"div-{div:04x}", loop, 1030, div, 0))
        loops = [0x6002, 0x7003, 0x2002, 0x3003, 0x107F] + [PAD] * 122 + [0]
        await play(c, loops, model_rows("loops", loops, 64, 0x100, 0))
        branches = [0xB000, 0xD083, PAD, 0x4085, 1, PAD]
        await play(c, branches, model_rows("sources", branches, 18, 256, 0, tx=(1,)))
        assert c.before["done"] and c.before["pc"] == 5
        results["directed"] = dict(c.counts)
        c.counts.clear()
        results["distinct_dividers"] = await random_runs(c)
        results["random"] = dict(c.counts)
    results["seed"] = SEED
    (OUT / "coverage.json").write_text(json.dumps(results, indent=2) + "\n")
    dut._log.info("PASS: random edges=10240 seed=512 %s", results["random"])
