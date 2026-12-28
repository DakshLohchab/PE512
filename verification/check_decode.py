"""Check one eligible PE-512 attempt through the public combinational pins."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random

import cocotb
from cocotb.triggers import Timer

from pe512.spec import VALID, base
from verification.vectors.decoder_cases import Probe, cases

DIGEST = "6d51e2b61be71e50b270d06ee154136ba17a974a5a5152e9bd8ae402716c4adf"
SEED = 512
EVENTS = (
    "commit",
    "blocked",
    "fault",
    "done",
    "timeout",
    "pin_write",
    "pull_req",
    "push_req",
)


def stimulus(word, **changes):
    values = {
        "word": word,
        "pc": 127,
        "x": 255,
        "y": 0,
        "osr": 0x8001,
        "isr": 0x4210,
        "direct_bit": 0,
        "jp_bit": 1,
        "owner_ok": 1,
        "tx_available": 1,
        "rx_room": 1,
        "tx_head": 0xCAFE,
        "timeout_if_miss": 0,
    }
    values.update(changes)
    return values


def model(s):
    """Map arbitrary states to the unchanged lane, with distinct sample sources."""
    c = Probe()
    c.pin_event = None
    lane = c.lanes[0]
    lane.enabled = True
    for name in ("pc", "x", "y", "osr", "isr"):
        setattr(lane, name, s[name])
    w = s["word"]
    pin = w & 31
    jp = 10 if pin != 10 else 0
    pins = (s["direct_bit"] << pin) | (s["jp_bit"] << jp)
    c.cfg[base(0) + 1] = jp
    c.cfg[base(0) + 2] = s["timeout_if_miss"]
    if s["owner_ok"] and 5 <= pin <= 17:
        c.owner[pin] = 1
    if s["tx_available"]:
        lane.tx.append(s["tx_head"])
    if not s["rx_room"]:
        lane.rx.extend(range(4))
    c._slot(0, lane.pc, w, pins)
    assert c.attempt == 1
    expected = {
        name + "_next": getattr(lane, name)
        for name in ("pc", "x", "y", "osr", "isr", "delay")
    }
    expected.update(
        legal=VALID[w],
        commit=c.commit,
        blocked=lane.blocked,
        fault=lane.fault,
        done=lane.done,
        timeout=(c.error >> 10) & 1,
        pin_write=c.pin_event is not None,
        pull_req=w & 0xF0FF == 0xB000,
        push_req=w & 0xF0FF == 0xC000,
    )
    if c.pin_event:
        expected["pin_id"], expected["pin_mode"] = c.pin_event
    if expected["push_req"]:
        expected["push_data"] = s["isr"]
    return expected


async def compare(dut, label, s, expected, valid=True):
    dut.attempt_valid.value = int(valid)
    for key, value in s.items():
        getattr(dut, key).value = value
    await Timer(1, unit="ns")
    wanted = expected.copy()
    if valid:
        w = s["word"]
        wanted.update(opcode=w >> 12, delay_field=w >> 8 & 15, operand=w & 255)
        wanted.setdefault("pin_id", w & 31)
    actual = {}
    for key in wanted:
        value = getattr(dut, key).value
        actual[key] = int(value) if value.is_resolvable else str(value)
    for key, target in wanted.items():
        if target != actual[key]:
            raise AssertionError(
                f"{label} {key} expected={int(target)} observed={actual[key]} "
                f"word={s['word']:04X} valid={valid} inputs={s} expected_fields={wanted} actual_fields={actual}"
            )
    assert sum(actual[k] for k in ("commit", "blocked", "fault")) == int(valid)
    return actual


async def directed(dut):
    tests = [
        ("jump", stimulus(0x1025), {"pc_next": 37}),
        ("jbit", stimulus(0xD0A5, jp_bit=0), {"pc_next": 37}),
        (
            "denied-push",
            stimulus(0xCF00, rx_room=0),
            {"blocked": 1, "isr_next": 0x4210},
        ),
        ("denied-out", stimulus(0x9005, owner_ok=0), {"fault": 1, "osr_next": 0x8001}),
        ("jp", stimulus(0x40A5, osr=0), {"pc_next": 37}),
        (
            "last-match",
            stimulus(0x5F80, direct_bit=1, jp_bit=0, osr=0, timeout_if_miss=1),
            {"commit": 1, "delay_next": 15},
        ),
        ("last-miss", stimulus(0x5F80, timeout_if_miss=1), {"fault": 1, "timeout": 1}),
        ("wait-block", stimulus(0x5080), {"blocked": 1}),
        ("explicit-fault", stimulus(2), {"legal": 1, "fault": 1}),
        ("padding", stimulus(0xF000), {"legal": 0, "fault": 1}),
        ("wrap-done", stimulus(0x0F01), {"done": 1, "pc_next": 0, "delay_next": 15}),
        ("denied-pin", stimulus(0x804A, owner_ok=0), {"fault": 1, "pin_write": 0}),
        ("bad-release", stimulus(0x8049), {"legal": 0, "pin_write": 0}),
        ("zero-count", stimulus(0x3007), {"y_next": 0, "pc_next": 0}),
        ("max-count", stimulus(0x2007), {"x_next": 254, "pc_next": 7}),
    ]
    for label, s, checks in tests:
        expected = model(s)
        assert checks.items() <= expected.items()
        await compare(dut, label, s, expected)
    idle = stimulus(0xCF00)
    held = dict.fromkeys(EVENTS, 0)
    held.update(
        pc_next=127,
        x_next=255,
        y_next=0,
        osr_next=0x8001,
        isr_next=0x4210,
        delay_next=0,
    )
    await compare(dut, "inactive", idle, held, valid=False)
    return len(tests) + 1


def record(counts, actual):
    counts["cases"] += 1
    for field in ("legal", *EVENTS):
        counts[field] += actual[field]


async def exhaustive(dut):
    digest = sha256()
    profiles = [Counter() for _ in range(3)]
    opcodes = {f"{op:X}": Counter() for op in range(16)}
    seen = [set() for _ in profiles]
    for profile, s, expected in cases():
        word = s["word"]
        assert profile in range(3) and word not in seen[profile]
        seen[profile].add(word)
        row = json.dumps([profile, s, expected], sort_keys=True, separators=(",", ":"))
        digest.update((row + "\n").encode("ascii"))
        actual = await compare(dut, f"profile={profile}", s, expected)
        record(profiles[profile], actual)
        record(opcodes[f"{word >> 12:X}"], actual)
    legal = {w for w, v in enumerate(VALID) if v}
    assert len(legal) == 24416 and len(VALID) - len(legal) == 41120
    assert seen == [
        set(range(65536)),
        legal,
        {w for w in legal if w >> 12 in (5, 8, 9)},
    ]
    assert all(c["cases"] >= 4096 for c in opcodes.values())
    assert [c["cases"] for c in profiles] == [65536, 24416, 1376]
    totals = sum(profiles, Counter())
    assert [totals[k] for k in ("cases", "commit", "blocked", "fault")] == [
        91328,
        48560,
        448,
        42320,
    ]
    assert digest.hexdigest() == DIGEST, digest.hexdigest()
    dut._log.info("PASS: 91328 reference attempts digest=%s", digest.hexdigest())
    return {
        "digest": digest.hexdigest(),
        "profiles": profiles,
        "opcodes": opcodes,
        "total": totals,
    }


async def randomized(dut):
    rng = Random(SEED)
    # Bias toward legal encodings even for sparse opcodes. Retain raw illegal words.
    operands = [[u for u in range(256) if VALID[op << 12 | u]] for op in range(16)]
    bins = {
        k: set()
        for k in ("pc", "x", "y", "osr_ends", "delay", "status", "samples", "tx_head")
    }
    counts = Counter()
    for i in range(10000):
        op = rng.randrange(16)
        u = (
            rng.choice(operands[op])
            if operands[op] and rng.randrange(4)
            else rng.randrange(256)
        )
        w = (op << 12) | (rng.randrange(16) << 8) | u
        s = stimulus(
            w,
            pc=rng.randrange(128),
            x=rng.randrange(256),
            y=rng.randrange(256),
            osr=rng.getrandbits(16),
            isr=rng.getrandbits(16),
            tx_head=rng.getrandbits(16),
            direct_bit=rng.getrandbits(1),
            jp_bit=rng.getrandbits(1),
            owner_ok=rng.getrandbits(1),
            tx_available=rng.getrandbits(1),
            rx_room=rng.getrandbits(1),
            timeout_if_miss=rng.getrandbits(1),
        )
        actual = await compare(dut, f"seed={SEED} index={i}", s, model(s))
        record(counts, actual)
        for k in ("pc", "x", "y", "tx_head"):
            bins[k].add(s[k])
        bins["osr_ends"].add((s["osr"] >> 15, s["osr"] & 1))
        bins["delay"].add(w >> 8 & 15)
        bins["status"].add((s["tx_available"], s["rx_room"]))
        bins["samples"].add(
            (s["jp_bit"], s["direct_bit"], s["owner_ok"], s["timeout_if_miss"])
        )
    for name, n in zip(bins, (128, 256, 256, 4, 16, 4, 16, 9000), strict=True):
        assert len(bins[name]) >= n, (name, len(bins[name]))
    return {
        "seed": SEED,
        "counts": counts,
        "distinct": {k: len(v) for k, v in bins.items()},
    }


@cocotb.test(timeout_time=1, timeout_unit="ms")
async def decode(dut):
    if not __debug__:
        raise RuntimeError("Assertions required")
    n = await directed(dut)
    results = await exhaustive(dut)
    results["directed"] = n
    results["random"] = await randomized(dut)
    Path("build/phase23/coverage.json").write_text(json.dumps(results, indent=2) + "\n")
    dut._log.info("PASS: decode directed=%d random=10000 seed=512", n)
