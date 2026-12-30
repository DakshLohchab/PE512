"""Generate only raw pin stimulus. Store expected trace separately from the simulator."""

import csv
import gzip
import hashlib
import json
import struct
import subprocess
import sys
from array import array
from pathlib import Path

from pe512.chip import Chip
from pe512.host import Bus

ROOT = Path("build/phase28")
ADDR = (*range(8), *range(16, 48))
ROW = struct.Struct("<8I")
REG = struct.Struct("<40H")
HASH = "179f59554f80076b6d4c0d0fe9036403a3f6ec3858a06107541402a0f86d7cc4"


class Model(Chip):
    def __init__(self):
        super().__init__(debug=True)
        self.stim = array("I")
        self.trace = bytearray()
        self.known = 0
        self.counts = 0

    def step(self, ui_in=4, uio_in=0, rst_n=True, ena=True):
        self.stim.append(
            ui_in | uio_in << 8 | rst_n << 16 | ena << 17 | (self.cycle == 0) << 18
        )
        old = self.running
        active = rst_n and ena
        returning = int(active and bool(self.read_pending))
        p = super().step(ui_in, uio_in, rst_n, ena)
        ctrl = returning << 7
        word = 0
        grants = 0
        if self.host_commit is not None:
            ctrl |= 1
            if self.host_commit >= 0:
                word = self.host_commit
                ctrl |= 2
                op, a, d = word >> 28, word >> 16 & 255, word & 65535
                if self.read_pending:
                    ctrl |= 64 | (1 << (8 + int(op == 12)))
                elif self.reply >> 28 == 0:
                    if op in (1, 11):
                        ctrl |= 0x500 << int(op == 11)
                        shift = 8 * (2 * int(op == 11) + (a >> 7))
                        length = max(self.known >> shift & 255, 1 + (a & 127))
                        self.known = (self.known & ~(255 << shift)) | length << shift
                    if op == 7:
                        ctrl |= 4
                    if op == 8:
                        ctrl |= 8
                    if op == 9:
                        ctrl |= d << 12
                if op == 5 and a < 4:
                    ctrl |= 16
                if op == 6 and a < 4 and d == 0:
                    ctrl |= 32
                if op == 13 and self.grant:
                    ctrl |= int(bool(a & 128)) << 4 | int(bool(a & 64)) << 5
                if self.grant:
                    t, r, _, tx, rx, *_ = self.grant
                    grants = tx << (8 + t) | rx << (12 + r)
                    if rx:
                        ctrl |= (self.reply & 65535) << 16
        if old and self.running:
            ctrl |= 768
        pull = push = done = fault = timeout = block = write = 0
        for ev, i, *details in self.events:
            if ev in ("timeout", "fault"):
                fault |= 1 << i
            if ev == "timeout":
                timeout |= 1 << i
            if ev == "commit":
                if self.lanes[i].done:
                    done |= 1 << i
                if details[1] >> 12 in (8, 9):
                    write |= 1 << i
            if ev == "attempt":
                if self.lanes[i].blocked:
                    block |= 1 << i
                if details[1] >> 12 == 11:
                    pull |= 1 << i
                if details[1] >> 12 == 12:
                    push |= 1 << i
        actions = (
            self.slot
            | self.commit << 4
            | grants
            | (pull & self.commit) << 16
            | (push & self.commit) << 20
            | pull << 24
            | push << 28
        )
        if not active or self.host_commit is not None or pull or push:
            self.counts = sum(
                (len(l.tx) | len(l.rx) << 12) << (3 * i)
                for i, l in enumerate(self.lanes)
            )
        pins = (
            p.uo_out
            | p.uio_out << 8
            | p.uio_oe << 16
            | self.length << 24
            | self.running << 30
            | bool(self.read_pending) << 31
        )
        pulses = (
            self.tick
            | self.attempt << 4
            | fault << 8
            | timeout << 12
            | done << 16
            | block << 20
            | write << 24
            | (done | fault) << 28
        )
        self.trace.extend(
            ROW.pack(
                actions, ctrl, word, pins, self.counts, self.reply, self.known, pulses
            )
        )
        # Only instruction attempts, commands, read returns and reset can change a visible register.
        if not active or self.attempt or self.host_commit is not None or returning:
            self.visible = REG.pack(*(self._read(a) for a in ADDR))
        self.trace.extend(self.visible)
        return p


class Replay(Bus):
    def __init__(self):
        super().__init__(Model())
        self.log = []
        self.reset_chip(1)
        self.half = 15

    def reset_chip(self, kind):
        self.pins = self.chip.step(rst_n=kind != 1, ena=kind != 2)
        self.q = self.chip.cycle * 2
        self.pending = 0

    def raw(self, w, **kw):
        value = super().raw(w, **kw)
        c = self.chip
        assert len(self.commits) == len(self.log) + 1
        c.stim[-1] |= 1 << 19

        self.log.append(
            (
                self.last_start,
                self.half,
                kw.get("bits", 32),
                self.commits[-1],
                c.cycle,
                w,
                value,
            )
        )
        return value


def offset(edge):
    return (edge - 1) * (ROW.size + REG.size)


def check(bus, name, out, save=False):
    c = bus.chip
    assert c.cycle == len(c.stim) and sys.byteorder == "little"
    result = subprocess.run(
        [ROOT / "native/Vcontroller_fixture"],
        input=c.stim.tobytes(),
        stdout=subprocess.PIPE,
        check=True,
        timeout=300,
    )
    got = result.stdout
    if got != c.trace:
        pos = 0
        for e, v in enumerate(c.stim, 1):
            size = ROW.size + REG.size
            if got[pos : pos + size] != c.trace[pos : pos + size]:
                context = {
                    "name": name,
                    "edge": e,
                    "raw": v,
                    "expected": c.trace[pos : pos + size].hex(),
                    "observed": got[pos : pos + size].hex(),
                }
                (out / "first.json").write_text(json.dumps(context, indent=2))
                raise AssertionError(context)
            pos += size
        raise AssertionError("trace length")
    rows = []
    for idx, (start, half, bits, commit, end, w, value) in enumerate(bus.log):
        shifted = 0
        for j in range(bits):
            e = (start + 13 + 2 * half * j) // 2
            shifted = 2 * shifted + (got[offset(e) + 12] & 1)
        assert shifted == value, (idx, shifted, value)
        assert got[offset(commit) + 4] & 1
        pos = offset(end)
        _, _, _, pins, _, reply, _, _ = ROW.unpack_from(got, pos)
        rows.append(
            [
                name,
                idx,
                0,
                half,
                start,
                w,
                commit,
                shifted,
                reply,
                end,
                pins & 255,
                pins >> 8 & 255,
                pins >> 16 & 255,
                *REG.unpack_from(got, pos + ROW.size),
            ]
        )
    if save:
        for suffix, contents in (("raw", c.stim.tobytes()), ("trace", got)):
            with gzip.open(out / f"{name}.{suffix}.gz", "wb", compresslevel=2) as f:
                f.write(contents)
    print("PASS", name, c.cycle, len(rows), hashlib.sha256(got).hexdigest(), flush=True)
    return rows, got


def appendix(out):
    src = ROOT / "model/controller.csv"
    assert hashlib.sha256(src.read_bytes()).hexdigest() == HASH
    with src.open() as f:
        header, *records = csv.reader(f)
    with (out / "observed.csv").open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        for name in ("control", "priority", "boot"):
            b = Replay()
            exp = [r for r in records if r[0] == name]
            for i, row in enumerate(exp):
                if i and int(row[2]):
                    b.reset_chip(int(row[2]))
                if not i and name == "boot":
                    b.reset_chip(1)
                b.half = int(row[3])
                b.raw(int(row[5]), start=int(row[4]))
            rows, _ = check(b, name, out, True)
            for r, target in zip(rows, exp, strict=True):
                r[2] = target[2]
                assert list(map(str, r)) == target, (r, target)
                writer.writerow(r)
            del b
    assert src.read_bytes() == (out / "observed.csv").read_bytes()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    out = ROOT / "run"
    out.mkdir(parents=True, exist_ok=True)
    appendix(out)
